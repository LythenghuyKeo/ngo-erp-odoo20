from math import isfinite

from odoo import api, fields, models
from odoo.addons.ngo_projects.models.access import check_funding_approver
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

    release_ids = fields.One2many("ngo.funding.release", "commitment_id", readonly=True)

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
                        "The purchase order and NGO budget line must belong to the same company."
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
            if any(commitment[field] < 0 for field in protected_fields):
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
                    "A commitment's purchase line and budget line cannot be changed after creation."
                )
            )

        return super().write(vals)

    def action_release(self, amount, reason):
        return self._record_release(amount, reason, final=False)

    def action_close(self, reason):
        return self._record_release(0.0, reason, final=True)

    def _record_release(self, amount, reason, *, final):
        check_funding_approver(self.env)
        self.ensure_one()
        self.check_access("read")
        self.allocation_id._lock()
        self.invalidate_recordset()
        if self.state != "open" or any(self.release_ids.mapped("is_final")):
            raise UserError(self.env._("Only open commitments can be released."))
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError(self.env._("A release reason is required."))
        if not isinstance(amount, (int, float)) or isinstance(amount, bool) or not isfinite(amount):
            raise ValidationError(self.env._("A finite release amount is required."))
        currency = self.currency_id
        released = sum(self.release_ids.mapped("amount"))
        rounded = currency.round(amount)
        if not final and (
            currency.compare_amounts(rounded, 0) <= 0
            or currency.compare_amounts(released + rounded, self.committed_amount) > 0
            or currency.compare_amounts(
                released + rounded + self.billed_amount, self.committed_amount
            )
            > 0
        ):
            raise ValidationError(self.env._("Release amount exceeds the releasable balance."))
        # A Funding Approver with read access authorized these server-owned fields.
        self.env["ngo.funding.release"].sudo().create(
            {
                "commitment_id": self.id,
                "amount": rounded,
                "is_final": final,
                "reason": reason.strip(),
                "approved_by": self.env.uid,
                "approved_on": fields.Datetime.now(),
            }
        )
        self.sudo()._apply_release_balance(released + rounded, final)
        return True

    def _apply_release_balance(self, released, final):
        self.write(
            {
                "released_amount": released,
                "open_amount": 0.0
                if final
                else max(0.0, self.committed_amount - self.billed_amount - released),
                "state": "closed" if final else self.state,
            }
        )
