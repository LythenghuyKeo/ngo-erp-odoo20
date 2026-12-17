"""Procurement checks for funding reservation release."""

from odoo import api, models
from odoo.addons.ngo_projects.domain.availability import reservation_open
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

    @api.depends(
        "released_amount",
        "expense_request_id.ngo_commitment_ids.billed_amount",
        "expense_request_id.ngo_commitment_ids.purchase_line_id.order_id.state",
    )
    def _compute_open_amount(self):
        super()._compute_open_amount()
        for reservation in self.filtered(lambda r: r.state == "reserved"):
            commitments = reservation.expense_request_id.ngo_commitment_ids
            # A confirmed order carries the exposure as commitments; counting the
            # reservation as well would count the same money twice.
            carried = any(
                commitment.purchase_line_id.order_id.state in ("purchase", "done")
                for commitment in commitments
            )
            reservation.open_amount = reservation.currency_id.round(
                reservation_open(
                    reservation.amount - reservation.released_amount,
                    sum(commitments.mapped("billed_amount")),
                    carried,
                )
            )
