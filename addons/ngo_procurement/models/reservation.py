"""Procurement checks for funding reservation release."""

from odoo import models
from odoo.exceptions import UserError


class NgoFundingReservation(models.Model):
    _inherit = "ngo.funding.reservation"

    def _check_release_allowed(self):
        super()._check_release_allowed()
        # Funding Approvers may not read purchase orders; check only this request's active link.
        active_order = (
            self.env["purchase.order"]
            .sudo()
            .search(
                [("ngo_active_expense_request_id", "=", self.expense_request_id.id)],
                limit=1,
            )
        )
        if active_order:
            raise UserError(
                self.env._("Cancel the active RFQ before releasing its expense reservation.")
            )
