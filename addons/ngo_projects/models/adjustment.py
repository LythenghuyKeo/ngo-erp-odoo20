"""Authorized, auditable changes to approved budget line amounts."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.adjustment_rules import (
    reduction_floor,
    validate_adjustment_deltas,
    validate_effective_date,
    validate_reason,
)
from .access import check_funding_approver, is_funding_approver, is_ngo_manager

HEADER_PROTECTED = frozenset({"state", "requested_by", "decided_by", "decided_on", "company_id"})
ROW_PROTECTED = frozenset({"amount_before", "amount_after"})


class NgoBudgetAdjustment(models.Model):
    _name = "ngo.budget.adjustment"
    _description = "NGO Budget Adjustment"
    _order = "id desc"

    allocation_id = fields.Many2one(
        "ngo.project.grant.allocation", required=True, ondelete="restrict", index=True
    )
    grant_id = fields.Many2one(related="allocation_id.grant_id", store=True)
    project_id = fields.Many2one(related="allocation_id.project_id", store=True)
    company_id = fields.Many2one(related="allocation_id.company_id", store=True)
    currency_id = fields.Many2one(related="allocation_id.currency_id", store=True)
    kind = fields.Selection(
        [("increase", "Increase"), ("decrease", "Decrease"), ("transfer", "Transfer")],
        required=True,
    )
    reason = fields.Text(required=True)
    effective_date = fields.Date(required=True)
    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved"), ("rejected", "Rejected")],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    requested_by = fields.Many2one(
        "res.users", readonly=True, copy=False, ondelete="restrict", default=lambda s: s.env.uid
    )
    decided_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    decided_on = fields.Datetime(readonly=True, copy=False)
    decision_reason = fields.Text(copy=False)
    line_ids = fields.One2many("ngo.budget.adjustment.line", "adjustment_id", string="Rows")

    def _check_requester(self, allocation):
        if self.env.su or is_funding_approver(self.env):
            return
        if not is_ngo_manager(self.env) or allocation.project_id.user_id != self.env.user:
            raise AccessError(
                self.env._(
                    "Only the assigned NGO Project Manager or a Funding Approver may "
                    "request budget adjustments."
                )
            )

    def _check_content_editor(self):
        # Only the requester shapes a pending request; an approver may only decide it.
        # Otherwise an approver could change amounts and approve under the requester's name.
        if not self.env.su and any(a.requested_by != self.env.user for a in self):
            raise AccessError(
                self.env._("Only the requester can edit a pending adjustment; approvers decide it.")
            )

    @api.model_create_multi
    def create(self, vals_list):
        self.check_access("create")
        values_list = []
        for vals in vals_list:
            if HEADER_PROTECTED.intersection(vals):
                raise AccessError(
                    self.env._("Adjustment state and decision fields belong to the workflow.")
                )
            allocation = self.env["ngo.project.grant.allocation"].browse(vals.get("allocation_id"))
            allocation.check_access("read")
            self._check_requester(allocation)
            values_list.append({**vals, "state": "draft", "requested_by": self.env.uid})
        adjustments = super().create(values_list)
        adjustments._check_request()
        return adjustments

    def write(self, vals):
        self.check_access("write")
        if HEADER_PROTECTED.intersection(vals) or "allocation_id" in vals:
            raise AccessError(
                self.env._("Adjustment allocation, state and decision fields cannot be changed.")
            )
        if "decision_reason" in vals and not self.env.su:
            check_funding_approver(self.env)
        self.invalidate_recordset(["state"])
        if any(adjustment.state != "draft" for adjustment in self):
            raise UserError(self.env._("Decided adjustments are retained and cannot be edited."))
        for adjustment in self:
            adjustment._check_requester(adjustment.allocation_id)
        if set(vals) - {"decision_reason"}:
            self._check_content_editor()
        result = super().write(vals)
        self._check_request()
        return result

    def unlink(self):
        raise UserError(
            self.env._("Budget adjustments are retained. Reject a draft instead of deleting it.")
        )

    def copy_data(self, default=None):
        raise UserError(self.env._("Create a new adjustment request instead of copying one."))

    def _check_request(self):
        """Validate a draft request; decided adjustments keep their approved snapshots."""
        for adjustment in self.filtered(lambda a: a.state == "draft"):
            allocation, currency = adjustment.allocation_id, adjustment.currency_id
            rows = adjustment.line_ids
            try:
                validate_reason(adjustment.reason)
                validate_effective_date(
                    adjustment.effective_date, allocation.date_start, allocation.date_end
                )
                validate_adjustment_deltas(
                    adjustment.kind, [currency.round(row.delta) for row in rows]
                )
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            lines = rows.budget_line_id
            if len(lines) != len(rows):
                raise ValidationError(
                    self.env._("A budget line can appear only once in an adjustment.")
                )
            if allocation.state != "approved" or any(
                line.allocation_id != allocation or line.state != "approved" for line in lines
            ):
                raise ValidationError(
                    self.env._(
                        "Adjust only approved budget lines of the approved allocation %(name)s.",
                        name=allocation.display_name,
                    )
                )

    def action_approve(self):
        check_funding_approver(self.env)
        self.check_access("write")
        allocations = self.allocation_id
        allocations.check_access("read")
        allocations._lock()
        self.invalidate_recordset(["state"])
        for adjustment in self:
            if adjustment.state != "draft":
                raise UserError(self.env._("Only draft adjustments can be approved."))
            if adjustment.requested_by == self.env.user:
                raise UserError(self.env._("You cannot approve your own adjustment request."))
        self._check_request()
        lines = self.line_ids.budget_line_id
        lines.invalidate_recordset(["amount", "state"])
        # sudo is limited to aggregating the selected lines; callers never see the underlying totals.
        availability = self.env["ngo.budget.availability"]._availability_for_lines(lines.sudo())
        floors = {
            line.id: reduction_floor(line.amount, availability["lines"][line.id]["available"])
            for line in lines
        }
        decided_on = fields.Datetime.now()
        for adjustment in self:
            for row in adjustment.line_ids:
                line, currency = row.budget_line_id, row.currency_id
                before = line.amount
                after = currency.round(before + row.delta)
                if row.delta < 0 and currency.compare_amounts(after, floors[line.id]) < 0:
                    raise ValidationError(
                        self.env._(
                            "Budget line %(line)s cannot be reduced to %(after)s: "
                            "%(floor)s is already spent or committed.",
                            line=line.display_name,
                            after=currency.format(after),
                            floor=currency.format(floors[line.id]),
                        )
                    )
                line._apply_adjusted_amount(after)
                super(NgoBudgetAdjustmentLine, row).write(
                    {"amount_before": before, "amount_after": after}
                )
            super(NgoBudgetAdjustment, adjustment).write(
                {"state": "approved", "decided_by": self.env.uid, "decided_on": decided_on}
            )
        # Funding authority never exceeds the allocation, even after increases.
        self.env["ngo.budget.line"]._check_allocation_ceiling(allocations)
        return True

    def action_reject(self):
        check_funding_approver(self.env)
        self.check_access("write")
        self.allocation_id._lock()
        self.invalidate_recordset(["state"])
        decided_on = fields.Datetime.now()
        for adjustment in self:
            if adjustment.state != "draft":
                raise UserError(self.env._("Only draft adjustments can be rejected."))
            try:
                reason = validate_reason(adjustment.decision_reason)
            except ValueError as exc:
                raise ValidationError(
                    self.env._("Provide a reason for rejecting the adjustment.")
                ) from exc
            super(NgoBudgetAdjustment, adjustment).write(
                {
                    "state": "rejected",
                    "decided_by": self.env.uid,
                    "decided_on": decided_on,
                    "decision_reason": reason,
                }
            )
        return True


class NgoBudgetAdjustmentLine(models.Model):
    _name = "ngo.budget.adjustment.line"
    _description = "NGO Budget Adjustment Row"
    _order = "adjustment_id, id"

    adjustment_id = fields.Many2one(
        "ngo.budget.adjustment", required=True, ondelete="restrict", index=True
    )
    budget_line_id = fields.Many2one(
        "ngo.budget.line", required=True, ondelete="restrict", index=True
    )
    company_id = fields.Many2one(related="adjustment_id.company_id", store=True)
    currency_id = fields.Many2one(related="adjustment_id.currency_id", store=True)
    state = fields.Selection(related="adjustment_id.state")
    kind = fields.Selection(related="adjustment_id.kind")
    effective_date = fields.Date(related="adjustment_id.effective_date")
    reason = fields.Text(related="adjustment_id.reason")
    decided_by = fields.Many2one(related="adjustment_id.decided_by")
    decided_on = fields.Datetime(related="adjustment_id.decided_on")
    delta = fields.Monetary(
        currency_field="currency_id", required=True, help="Signed change to the line amount."
    )
    amount_before = fields.Monetary(currency_field="currency_id", readonly=True, copy=False)
    amount_after = fields.Monetary(currency_field="currency_id", readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if any(ROW_PROTECTED.intersection(vals) for vals in vals_list):
            raise AccessError(self.env._("Adjustment snapshots are recorded by the workflow."))
        adjustments = self.env["ngo.budget.adjustment"].browse(
            [vals["adjustment_id"] for vals in vals_list if vals.get("adjustment_id")]
        )
        adjustments.check_access("write")
        if any(adjustment.state != "draft" for adjustment in adjustments):
            raise UserError(self.env._("Decided adjustments are retained and cannot be edited."))
        adjustments._check_content_editor()
        return super().create(vals_list)

    def write(self, vals):
        if ROW_PROTECTED.intersection(vals) or {"adjustment_id", "budget_line_id"} & set(vals):
            raise AccessError(self.env._("Adjustment snapshots and links cannot be changed."))
        self.adjustment_id.check_access("write")
        if any(row.adjustment_id.state != "draft" for row in self):
            raise UserError(self.env._("Decided adjustments are retained and cannot be edited."))
        self.adjustment_id._check_content_editor()
        result = super().write(vals)
        self.adjustment_id._check_request()
        return result

    def unlink(self):
        self.adjustment_id.check_access("write")
        if any(row.adjustment_id.state != "draft" for row in self):
            raise UserError(self.env._("Decided adjustments are retained and cannot be edited."))
        adjustments = self.adjustment_id
        adjustments._check_content_editor()
        result = super().unlink()
        adjustments._check_request()
        return result
