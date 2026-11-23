"""Planned donor funding installments, distinct from received cash.

A schedule row is a promise of future funding. It never raises spending authority
and is deliberately decoupled from the allocation/budget capacity protocol.
"""

from odoo import api, fields, models
from odoo.addons.ngo_grants.domain.grant_rules import validate_agreement
from odoo.addons.ngo_grants.models.grant import is_grant_manager
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.funding_rules import validate_funding_amount


class NgoFundingSchedule(models.Model):
    _name = "ngo.funding.schedule"
    _description = "NGO Donor Funding Schedule"
    _order = "due_date, id"
    _check_company_auto = True

    PROTECTED_CREATE = frozenset({"company_id", "currency_id", "state", "cancel_reason"})
    IMMUTABLE = frozenset({"grant_id", "company_id", "currency_id", "state"})

    grant_id = fields.Many2one(
        "ngo.grant", required=True, ondelete="cascade", index=True, check_company=True
    )
    company_id = fields.Many2one(related="grant_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="grant_id.currency_id", store=True)
    label = fields.Char(string="Installment")
    amount = fields.Monetary(required=True, currency_field="currency_id")
    due_date = fields.Date(required=True, string="Expected Date")
    state = fields.Selection(
        [("planned", "Planned"), ("cancelled", "Cancelled")],
        default="planned",
        required=True,
        readonly=True,
        copy=False,
    )
    cancel_reason = fields.Char(readonly=True, copy=False)
    receipt_ids = fields.One2many("ngo.funding.receipt", "schedule_id", readonly=True, copy=False)
    received_total = fields.Monetary(
        compute="_compute_received_total", currency_field="currency_id"
    )

    @api.depends("grant_id", "due_date", "label")
    def _compute_display_name(self):
        for schedule in self:
            grant_name = schedule.grant_id.name if schedule.grant_id else "?"
            label = schedule.label or (
                schedule.due_date.strftime("%Y-%m-%d") if schedule.due_date else "?"
            )
            schedule.display_name = f"{grant_name} — {label}"

    @api.depends("receipt_ids.amount", "receipt_ids.state")
    def _compute_received_total(self):
        for schedule in self:
            schedule.received_total = sum(
                schedule.receipt_ids.filtered(lambda r: r.state == "received").mapped("amount")
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_manager_access()
        prepared = []
        for vals in vals_list:
            if self.PROTECTED_CREATE.intersection(vals):
                raise AccessError(
                    self.env._("Funding schedule company, currency and state are server-managed.")
                )
            values = dict(vals)
            values.setdefault("grant_id", self.env.context.get("default_grant_id"))
            grant = self.env["ngo.grant"].browse(values.get("grant_id"))
            if not grant:
                raise ValidationError(self.env._("A grant is required for a funding schedule."))
            grant.check_access("read")
            self._check_grant_eligible(grant)
            self._check_amount_value(values.get("amount"))
            values["state"] = "planned"
            prepared.append(values)
        schedules = super().create(prepared)
        schedules._post_write_validate()
        return schedules

    def write(self, vals):
        self.check_access("write")
        if self.IMMUTABLE.intersection(vals):
            raise UserError(self.env._("Grant, company, currency and state cannot be changed."))
        if "cancel_reason" in vals:
            raise UserError(self.env._("Record a reason through the cancel action."))
        if any(schedule.state != "planned" for schedule in self):
            raise UserError(self.env._("Only planned installments can be edited."))
        if "amount" in vals:
            self._check_amount_value(vals["amount"])
        result = super().write(vals)
        self._post_write_validate()
        return result

    def action_cancel(self, reason=None):
        """Cancel planned installments, keeping the row and its reason."""
        self._check_manager_access()
        self.check_access("write")
        reason = (reason or self.env.context.get("default_cancel_reason") or "").strip()
        if not reason:
            raise UserError(self.env._("A cancellation reason is required."))
        for schedule in self:
            if schedule.state != "planned":
                raise UserError(self.env._("Only planned installments can be cancelled."))
        # Trusted private transition; the normal ORM write ACL already ran above.
        return super().write({"state": "cancelled", "cancel_reason": reason})

    @api.ondelete(at_uninstall=False)
    def _no_unlink_decided(self):
        raise UserError(
            self.env._("Cancel planned installments instead of deleting their history.")
        )

    def copy_data(self, default=None):
        raise UserError(self.env._("Plan a new donor installment instead of copying one."))

    def _check_grant_eligible(self, grant):
        if not grant.company_id:
            raise ValidationError(self.env._("The grant has no assigned company."))
        try:
            validate_agreement(grant.agreement_reference, grant.start_date, grant.end_date)
        except ValueError as exc:
            raise ValidationError(
                self.env._(
                    "Plan installments only after the grant has an agreement reference and dates."
                )
            ) from exc

    def _check_amount_value(self, amount):
        try:
            validate_funding_amount(amount)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def _post_write_validate(self):
        for schedule in self:
            if schedule.currency_id.compare_amounts(schedule.amount, 0) <= 0:
                raise ValidationError(
                    self.env._("Installment amount must be positive at currency precision.")
                )

    def _check_manager_access(self):
        if not self.env.su and not is_grant_manager(self.env):
            raise AccessError(
                self.env._("Only Grant Managers can maintain donor funding schedules.")
            )
