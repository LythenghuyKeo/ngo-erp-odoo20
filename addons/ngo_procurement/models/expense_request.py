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
    ngo_commitment_ids = fields.One2many(
        "ngo.funding.commitment",
        "expense_request_id",
        string="Funding Commitments",
        readonly=True,
        copy=False,
        groups="ngo_projects.group_ngo_project_viewer",
    )
