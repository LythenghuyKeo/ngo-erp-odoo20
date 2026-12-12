from odoo import fields, models


class ExpenseRequest(models.Model):
    _inherit = "ngo.expense.request"

    purchase_order_ids = fields.One2many(
        "purchase.order",
        "ngo_expense_request_id",
        string="Purchase Orders",
        readonly=True,
        copy=False,
        groups="purchase.group_purchase_user",
    )
