"""Retained history of each release of a funding reservation."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class NgoFundingReservationRelease(models.Model):
    _name = "ngo.funding.reservation.release"
    _description = "NGO Funding Reservation Release"
    _order = "id"

    reservation_id = fields.Many2one(
        "ngo.funding.reservation",
        required=True,
        index=True,
        ondelete="restrict",
        readonly=True,
    )
    company_id = fields.Many2one(related="reservation_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="reservation_id.currency_id", store=True)
    amount = fields.Monetary(required=True, readonly=True, currency_field="currency_id")
    balance_before = fields.Monetary(
        required=True,
        readonly=True,
        currency_field="currency_id",
        help="Open balance of the reservation when this release was made.",
    )
    is_final = fields.Boolean(readonly=True)
    reason = fields.Text(required=True, readonly=True)
    released_by = fields.Many2one("res.users", required=True, readonly=True, ondelete="restrict")
    released_on = fields.Datetime(required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(self.env._("Use the reservation release action."))
        return super().create(vals_list)

    @api.constrains("amount", "balance_before", "is_final", "reason")
    def _check_release(self):
        for release in self:
            currency = release.currency_id
            amount_sign = currency.compare_amounts(release.amount, 0)
            if (
                amount_sign < 0
                or (not release.is_final and amount_sign == 0)
                or currency.compare_amounts(release.amount, release.balance_before) > 0
            ):
                raise ValidationError(
                    self.env._("A release must be positive and within the open balance.")
                )
            if not (release.reason or "").strip():
                raise ValidationError(self.env._("A release reason is required."))

    def write(self, vals):
        raise UserError(self.env._("Reservation release records cannot be changed."))

    @api.ondelete(at_uninstall=False)
    def _unlink_retained_release(self):
        raise UserError(self.env._("Reservation release records cannot be deleted."))
