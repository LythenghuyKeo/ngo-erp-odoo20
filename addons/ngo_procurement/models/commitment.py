from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class NgoFundingCommitment(models.Model):
    _name = "ngo.funding.commitment"
    _description = "NGO Funding Commitment"
    _order = "id desc"

    purchase_line_id = fields.Many2one(
        "purchase.order.line",
        required=True,
        index=True,
        ondelete="restrict",
        copy=False,
    )
    expense_request_id = fields.Many2one(
        "ngo.expense.request",
        ondelete="restrict",
        copy=False,
    )
    budget_line_id = fields.Many2one(
        "ngo.budget.line",
        required=True,
        ondelete="restrict",
        index=True,
    )
    grant_id = fields.Many2one(
        "ngo.grant",
        related="budget_line_id.grant_id",
        store=True,
    )
    allocation_id = fields.Many2one(
        "ngo.project.grant.allocation",
        related="budget_line_id.allocation_id",
        store=True,
    )
    company_id = fields.Many2one(
        "res.company",
        related="budget_line_id.company_id",
        store=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="budget_line_id.currency_id",
        store=True,
    )

    committed_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
    )
    billed_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
    )
    released_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
    )
    open_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
    )
    overbilled_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
    )

    state = fields.Selection(
        [
            ("open", "Open"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        default="open",
        required=True,
        readonly=True,
        copy=False,
    )

    _unique_purchase_line = models.Constraint(
        "UNIQUE(purchase_line_id)",
        "A purchase order line can have only one NGO funding commitment.",
    )

    @api.constrains("purchase_line_id", "budget_line_id")
    def _check_funding_company(self):
        """A commitment must use funding from its purchase company's ledger."""
        for commitment in self:
            purchase_company = commitment.purchase_line_id.order_id.company_id
            funding_company = commitment.budget_line_id.company_id

            if purchase_company != funding_company:
                raise ValidationError(
                    self.env._(
                        "The purchase order and NGO budget line must belong "
                        "to the same company."
                    )
                )

    @api.constrains(
        "committed_amount",
        "released_amount",
        "open_amount",
        "overbilled_amount",
    )
    def _check_nonnegative_financial_amounts(self):
        """Reject negative obligation balances and release amounts."""
        protected_fields = (
            "committed_amount",
            "released_amount",
            "open_amount",
            "overbilled_amount",
        )
        for commitment in self:
            if any(
                commitment[field] < 0
                for field in protected_fields
            ):
                raise ValidationError(
                    self.env._(
                        "Commitment, release, open balance, and "
                        "overbilling amounts cannot be negative."
                    )
                )

    def write(self, vals):
        """Prevent reassignment of a commitment's source and funding."""
        immutable_fields = {
            "purchase_line_id",
            "budget_line_id",
            "expense_request_id",
        }

        if immutable_fields.intersection(vals):
            raise UserError(
                self.env._(
                    "A commitment's purchase line and budget line "
                    "cannot be changed after creation."
                )
            )

        return super().write(vals)
