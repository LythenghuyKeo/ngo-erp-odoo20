"""Authorized funding associations, retained decisions and capacity validation."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.project_rules import validate_amount, validate_window
from .access import check_funding_approver, is_funding_approver, is_ngo_manager

PROTECTED = frozenset(
    {
        "approved_by",
        "approved_on",
        "ever_approved",
        "company_id",
        "currency_id",
        "event_ids",
        "budget_line_ids",
    }
)


class NgoProjectGrantAllocation(models.Model):
    _name = "ngo.project.grant.allocation"
    _description = "NGO Project Grant Allocation"
    _rec_name = "project_id"
    _order = "id desc"
    _check_company_auto = True

    grant_id = fields.Many2one("ngo.grant", required=True, ondelete="restrict", check_company=True)
    project_id = fields.Many2one(
        "project.project", required=True, ondelete="restrict", check_company=True
    )
    company_id = fields.Many2one(related="project_id.company_id", store=True)
    currency_id = fields.Many2one(related="grant_id.currency_id", store=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)
    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved"), ("cancelled", "Cancelled")],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    ever_approved = fields.Boolean(readonly=True, copy=False)
    approved_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    approved_on = fields.Datetime(readonly=True, copy=False)
    decision_reason = fields.Text(copy=False)
    event_ids = fields.One2many(
        "ngo.project.grant.event", "allocation_id", readonly=True, copy=False
    )

    budget_line_ids = fields.One2many("ngo.budget.line", "allocation_id", readonly=True, copy=False)
    ngo_budgeted_amount = fields.Monetary(
        compute="_compute_budget_totals", currency_field="currency_id"
    )
    ngo_unbudgeted_amount = fields.Monetary(
        compute="_compute_budget_totals", currency_field="currency_id"
    )

    @api.depends("budget_line_ids.amount", "budget_line_ids.state", "amount")
    def _compute_budget_totals(self):
        for allocation in self:
            allocation.ngo_budgeted_amount = sum(
                allocation.budget_line_ids.filtered(
                    lambda line: line.state in {"approved", "closed"}
                ).mapped("amount")
            )
            allocation.ngo_unbudgeted_amount = allocation.amount - allocation.ngo_budgeted_amount

    def _check_budget_children(self, amount=None, withdrawing=False):
        held = self.env["ngo.budget.line"]._held(self.ids)
        for allocation in self:
            children = held.filtered(lambda line: line.allocation_id == allocation)
            if children and (withdrawing or allocation.state != "approved"):
                raise UserError(
                    self.env._(
                        "Withdraw authorized category budgets before returning or cancelling the allocation."
                    )
                )
            ceiling = allocation.amount if amount is None else amount
            if allocation.currency_id.compare_amounts(sum(children.mapped("amount")), ceiling) > 0:
                raise ValidationError(
                    self.env._("Allocation cannot be less than authorized category budgets.")
                )

    _grant_project_unique = models.Constraint(
        "UNIQUE(grant_id, project_id)",
        "A grant/project pair already exists; amend its retained allocation.",
    )

    def _check_editor(self, creating=False):
        for allocation in self:
            if self.env.su:
                continue
            if not creating and is_funding_approver(self.env):
                continue
            if not is_ngo_manager(self.env) or allocation.project_id.user_id != self.env.user:
                raise AccessError(
                    self.env._("Only assigned NGO Project Managers may prepare allocations.")
                )
            if allocation.ever_approved:
                raise AccessError(
                    self.env._("Only Funding Approvers may amend previously approved allocations.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        clean_context = {
            k: v
            for k, v in self.env.context.items()
            if k
            not in {
                "default_company_id",
                "default_currency_id",
                "default_event_ids",
                "default_budget_line_ids",
                "default_decision_reason",
            }
        }
        self = self.with_context(clean_context)
        values_list = []
        grants, projects = set(), set()
        for vals in vals_list:
            if PROTECTED.intersection(vals):
                raise AccessError(
                    self.env._("Funding audit and derived fields are server-managed.")
                )
            if vals.get("state", self.env.context.get("default_state", "draft")) != "draft":
                raise UserError(self.env._("Allocations must be created in Draft."))
            values = dict(vals)
            for endpoint in ("grant_id", "project_id"):
                values.setdefault(endpoint, self.env.context.get(f"default_{endpoint}"))
            grant = self.env["ngo.grant"].browse(values.get("grant_id"))
            project = self.env["project.project"].browse(values.get("project_id"))
            grant.check_access("read")
            project.check_access("read")
            if not self.env.su and (
                not is_ngo_manager(self.env) or project.user_id != self.env.user
            ):
                raise AccessError(
                    self.env._("Only assigned NGO Project Managers may prepare allocations.")
                )
            values.update(
                {
                    "state": "draft",
                    "approved_by": False,
                    "approved_on": False,
                    "ever_approved": False,
                    "decision_reason": False,
                }
            )
            grants.update(grant.ids)
            projects.update(project.ids)
            self.new(values)._validate_integrity()
            values_list.append(values)
        self.env["ngo.funding.policy"]._lock(grants, projects)
        allocations = super().create(values_list)
        allocations._check_editor(creating=True)
        allocations._validate_integrity()
        return allocations

    def write(self, vals):
        self.check_access("write")
        self._check_editor()
        if PROTECTED.intersection(vals) or {"grant_id", "project_id"}.intersection(vals):
            raise AccessError(
                self.env._("Allocation endpoints, audit and derived fields cannot be changed.")
            )
        if "state" in vals:
            raise UserError(self.env._("Use the allocation decision actions to change state."))
        if set(vals) - {"decision_reason"} and any(a.state != "draft" for a in self):
            raise UserError(self.env._("Return the allocation to Draft before amending it."))
        if "decision_reason" in vals and not self.env.su:
            check_funding_approver(self.env)
        self._lock()
        if "amount" in vals:
            self._check_budget_children(amount=vals["amount"])
        result = super().write(vals)
        self._validate_integrity()
        return result

    def _lock(self):
        self.env["ngo.funding.policy"]._lock(
            self.mapped("grant_id").ids, self.mapped("project_id").ids, self.ids
        )

    def _validate_integrity(self):
        for allocation in self:
            grant, project = allocation.grant_id, allocation.project_id
            if not project.is_ngo_project or not grant.company_id or not project.company_id:
                raise ValidationError(
                    self.env._(
                        "Allocations require an NGO project and explicitly assigned grant company."
                    )
                )
            if grant.company_id != project.company_id:
                raise ValidationError(self.env._("Grant and project companies must match."))
            if (
                grant.currency_id != project.currency_id
                or project.currency_id != project.company_id.currency_id
            ):
                raise ValidationError(
                    self.env._("Allocation currencies must equal the common company currency.")
                )
            grant._validate_funding_company()
            project._validate_ngo()
            try:
                validate_amount(allocation.amount)
                validate_window(
                    allocation.date_start, allocation.date_end, grant.start_date, grant.end_date
                )
                validate_window(
                    allocation.date_start, allocation.date_end, project.date_start, project.date
                )
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            if allocation.currency_id.compare_amounts(allocation.amount, 0) <= 0:
                raise ValidationError(
                    self.env._("Allocation amount must be positive at currency precision.")
                )
        if not self:
            return
        self._check_budget_children()
        # Complete integrity totals must not depend on caller filters. These sudo
        # reads return only success or generic validation errors, never hidden sums.
        all_allocations = (
            self.env["ngo.funding.policy"]
            ._allocations(
                self.mapped("grant_id").ids,
                self.mapped("project_id").ids,
            )
            .filtered(lambda a: a.state == "approved")
        )
        for grant in self.mapped("grant_id"):
            total = sum(all_allocations.filtered(lambda a: a.grant_id == grant).mapped("amount"))
            if grant.currency_id.compare_amounts(total, grant.amount) > 0:
                raise ValidationError(self.env._("Approved allocations exceed the grant award."))
        for project in self.mapped("project_id"):
            total = sum(
                all_allocations.filtered(lambda a: a.project_id == project).mapped("amount")
            )
            if project.currency_id.compare_amounts(total, project.ngo_budget_amount) > 0:
                raise ValidationError(self.env._("Approved allocations exceed the project budget."))

    def _decide(self, action):
        check_funding_approver(self.env)
        self.check_access("write")
        self._lock()
        targets = {
            ("draft", "approve"): "approved",
            ("draft", "cancel"): "cancelled",
            ("approved", "cancel"): "cancelled",
            ("approved", "return"): "draft",
            ("cancelled", "return"): "draft",
        }
        reasons = {}
        for allocation in self:
            if (allocation.state, action) not in targets:
                raise UserError(self.env._("Invalid allocation decision for its current state."))
            if action != "approve":
                reason = (allocation.decision_reason or "").strip()
                if not reason:
                    raise ValidationError(
                        self.env._("Provide a reason for cancellation or return to Draft.")
                    )
                reasons[allocation.id] = reason
            elif allocation.grant_id.state != "active" or not allocation.project_id.active:
                raise UserError(
                    self.env._("Approval requires an Active grant and a non-archived NGO project.")
                )
        if action in {"cancel", "return"}:
            self._check_budget_children(withdrawing=True)
        self._validate_integrity()
        actor_id, decided_on = self.env.uid, fields.Datetime.now()
        # Determine prospective totals BEFORE changing anything, so invalid batches
        # have no partial state/audit mutation even if a caller catches the error.
        if action == "approve":
            approved = (
                self.env["ngo.funding.policy"]
                ._allocations(
                    self.mapped("grant_id").ids,
                    self.mapped("project_id").ids,
                )
                .filtered(lambda a: a.state == "approved")
            )
            combined = approved | self.sudo()
            for grant in self.mapped("grant_id"):
                if (
                    grant.currency_id.compare_amounts(
                        sum(combined.filtered(lambda a: a.grant_id == grant).mapped("amount")),
                        grant.amount,
                    )
                    > 0
                ):
                    raise ValidationError(self.env._("Approval would exceed the grant award."))
            for project in self.mapped("project_id"):
                if (
                    project.currency_id.compare_amounts(
                        sum(combined.filtered(lambda a: a.project_id == project).mapped("amount")),
                        project.ngo_budget_amount,
                    )
                    > 0
                ):
                    raise ValidationError(self.env._("Approval would exceed the project budget."))
        for allocation in self:
            values = {"state": targets[allocation.state, action], "decision_reason": False}
            if action == "approve":
                values.update(
                    {"ever_approved": True, "approved_by": actor_id, "approved_on": decided_on}
                )
            # Trusted private transition; still enforces the normal ORM write ACL.
            super(NgoProjectGrantAllocation, allocation).write(values)
        self.env["ngo.project.grant.event"]._append(self, action, actor_id, decided_on, reasons)
        return True

    def action_approve(self):
        return self._decide("approve")

    def action_cancel(self):
        return self._decide("cancel")

    def action_return_to_draft(self):
        return self._decide("return")

    def unlink(self):
        self.check_access("unlink")
        self._check_editor()
        self._lock()
        if any(a.state != "draft" or a.ever_approved or a.event_ids for a in self):
            raise UserError(self.env._("Decided allocation history cannot be deleted."))
        return super().unlink()

    def copy_data(self, default=None):
        raise UserError(
            self.env._(
                "Create an explicit new grant/project association instead of copying funding."
            )
        )

    @api.model
    def _window_action(self, endpoint, record_id):
        self.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Grant Allocations"),
            "res_model": self._name,
            "view_mode": "list,form",
            "domain": [(endpoint, "=", record_id)],
            "context": {f"default_{endpoint}": record_id},
        }
