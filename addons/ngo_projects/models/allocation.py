import math

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .funding import APPROVER, lock_funding, require_role, validate_totals


class ProjectGrantAllocation(models.Model):
    _name = "ngo.project.grant.allocation"
    _description = "Project Grant Funding Allocation"
    _inherit = ["mail.thread"]
    _rec_name = "grant_id"
    _check_company_auto = True

    project_id = fields.Many2one(
        "project.project", required=True, ondelete="restrict", index=True, check_company=True
    )
    grant_id = fields.Many2one(
        "ngo.grant", required=True, ondelete="restrict", index=True, check_company=True
    )
    company_id = fields.Many2one(related="project_id.company_id", store=True, readonly=True)
    currency_id = fields.Many2one(related="grant_id.currency_id", readonly=True)
    amount = fields.Monetary(required=True, tracking=True)
    date_start = fields.Date(tracking=True)
    date_end = fields.Date(tracking=True)
    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved"), ("cancelled", "Cancelled")],
        required=True,
        default="draft",
        copy=False,
        tracking=True,
    )
    approved_by = fields.Many2one(
        "res.users", readonly=True, copy=False, tracking=True, ondelete="restrict"
    )
    approved_on = fields.Datetime(readonly=True, copy=False, tracking=True)

    _pair_unique = models.Constraint(
        "UNIQUE(project_id, grant_id)", "A grant/project pair may have only one allocation."
    )
    _positive_amount = models.Constraint("CHECK(amount > 0)", "Allocation amount must be positive.")
    _ordered_dates = models.Constraint(
        "CHECK(date_end >= date_start)", "Allocation end date cannot precede its start date."
    )

    def _validate_links(self):
        for row in self:
            if not row.project_id.is_ngo_project:
                raise ValidationError("Allocate funding only to NGO projects.")
            if not row.company_id or row.company_id != row.grant_id.company_id:
                raise ValidationError("Grant and project must belong to the same company.")
            if row.currency_id != row.project_id.currency_id:
                raise ValidationError(
                    "Grant and project currencies must match; FX allocation is deferred."
                )
            if not math.isfinite(row.amount) or row.currency_id.compare_amounts(row.amount, 0) <= 0:
                raise ValidationError(
                    "Allocation amount must be finite and positive at currency precision."
                )

    def _validate_approved(self):
        self._validate_links()
        for row in self.filtered(lambda r: r.state == "approved"):
            project, grant = row.project_id, row.grant_id
            if not all(
                (
                    row.date_start,
                    row.date_end,
                    project.date_start,
                    project.date,
                    grant.start_date,
                    grant.end_date,
                )
            ):
                raise ValidationError(
                    "Approved funding requires allocation, project and grant dates."
                )
            if not (
                project.date_start <= row.date_start <= row.date_end <= project.date
                and grant.start_date <= row.date_start <= row.date_end <= grant.end_date
            ):
                raise ValidationError(
                    "The allocation period must fit within both project and grant dates."
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault("state", "draft")
            vals.setdefault("project_id", self.env.context.get("default_project_id"))
            vals.setdefault("grant_id", self.env.context.get("default_grant_id"))
            if not vals["project_id"] or not vals["grant_id"]:
                raise ValidationError("Select a saved project and grant before allocating funding.")
            if set(vals) & {"approved_by", "approved_on", "company_id", "currency_id"}:
                raise AccessError("Approval metadata and related fields are server-managed.")
            vals.update(approved_by=False, approved_on=False)
            if vals.get("state", "draft") != "draft":
                raise ValidationError("Create draft allocations, then request approval.")
            project = self.env["project.project"].browse(vals.get("project_id"))
            grant = self.env["ngo.grant"].browse(vals.get("grant_id"))
            project.check_access("write")
            project._check_ngo_editor()
            grant.check_access("read")
            amount = vals.get("amount", 0)
            if not math.isfinite(amount) or grant.currency_id.compare_amounts(amount, 0) <= 0:
                raise ValidationError(
                    "Allocation amount must be finite and positive at currency precision."
                )
            if project.ngo_state in ("closed", "cancelled"):
                raise ValidationError("Cannot add funding to a terminal project.")
        lock_funding(
            self.env, [v["grant_id"] for v in vals_list], [v["project_id"] for v in vals_list]
        )
        rows = super().create(vals_list)
        rows._validate_links()
        return rows

    def write(self, vals):
        self.check_access("write")
        if set(vals) & {
            "state",
            "approved_by",
            "approved_on",
            "company_id",
            "currency_id",
            "project_id",
            "grant_id",
        }:
            raise AccessError(
                "Use the funding actions; endpoints and approval metadata cannot be edited."
            )
        lock_funding(self.env, self.grant_id.ids, self.project_id.ids)
        if any(row.state != "draft" for row in self):
            raise UserError("Only draft allocations may be edited; request an amendment first.")
        self.project_id._check_ngo_editor()
        result = super().write(vals)
        self._validate_links()
        return result

    def _transition(self, target, reason=None):
        require_role(self.env, APPROVER)
        self.check_access("write")
        lock_funding(self.env, self.grant_id.ids, self.project_id.ids)
        allowed = {
            ("draft", "approved"),
            ("draft", "cancelled"),
            ("approved", "cancelled"),
            ("cancelled", "draft"),
        }
        for row in self:
            if (row.state, target) not in allowed:
                raise UserError("Invalid allocation transition.")
            if target == "approved":
                if row.grant_id.state != "active" or row.project_id.ngo_state in (
                    "closed",
                    "cancelled",
                ):
                    raise ValidationError(
                        "Approval needs an active grant and a nonterminal project."
                    )
            elif row.state == "approved":
                row._check_no_obligations()
            vals = {"state": target}
            if target == "approved":
                vals.update(approved_by=self.env.uid, approved_on=fields.Datetime.now())
            # Call the inherited ORM directly only after authorization and locks;
            # RPC/import writes cannot invoke this private transition helper.
            super(ProjectGrantAllocation, row).write(vals)
            if reason:
                row.message_post(body=reason)
        self._validate_approved()
        validate_totals(self.env, self.grant_id, self.project_id)
        return True

    def action_approve(self):
        return self._transition("approved")

    def action_cancel(self):
        return self._transition("cancelled")

    def action_reset_draft(self):
        return self._transition("draft")

    def action_amend(self, reason):
        require_role(self.env, APPROVER)
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("An amendment reason is required.")
        self.check_access("write")
        lock_funding(self.env, self.grant_id.ids, self.project_id.ids)
        if any(row.state != "approved" for row in self):
            raise UserError("Only approved allocations may be amended.")
        # This addon has no commitment/expense model. A future integration must
        # override _check_no_obligations before introducing such records.
        self._check_no_obligations()
        super().write({"state": "draft"})
        for row in self:
            row.message_post(body=reason.strip())
        validate_totals(self.env, self.grant_id, self.project_id)
        return True

    def action_open_amendment(self):
        self.ensure_one()
        require_role(self.env, APPROVER)
        self.check_access("write")
        return {
            "type": "ir.actions.act_window",
            "name": "Amend Funding Allocation",
            "res_model": "ngo.allocation.amend.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_allocation_id": self.id},
        }

    def _check_no_obligations(self):
        """Integration boundary: downstream finance addons must override this."""
        return True

    def unlink(self):
        self.check_access("unlink")
        lock_funding(self.env, self.grant_id.ids, self.project_id.ids)
        self.project_id._check_ngo_editor()
        if any(row.state != "draft" or row.approved_on for row in self):
            raise UserError("Funding approval history cannot be deleted.")
        return super().unlink()


class AllocationAmendWizard(models.TransientModel):
    _name = "ngo.allocation.amend.wizard"
    _description = "Amend Funding Allocation"

    allocation_id = fields.Many2one("ngo.project.grant.allocation", required=True, readonly=True)
    reason = fields.Text(required=True)

    def action_apply(self):
        self.ensure_one()
        self.allocation_id.action_amend(self.reason)
        return {"type": "ir.actions.act_window_close"}
