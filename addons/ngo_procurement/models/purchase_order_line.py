from odoo import api, models


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        # A line added after confirmation is a new obligation on the same reservation.
        confirmed = lines.order_id.filtered(lambda order: order.state in ("purchase", "done"))
        confirmed._sync_ngo_commitments()
        return lines
