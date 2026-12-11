from odoo import api, fields, models
from odoo.addons.ngo_projects.models.access import check_funding_approver
from odoo.exceptions import AccessError, UserError, ValidationError

EXPENSE_TYPES = {"expense", "expense_direct_cost", "expense_depreciation"}


class NgoBillAttribution(models.Model):
    _name = "ngo.funding.bill.attribution"
    _description = "NGO Vendor Bill Attribution"

    move_line_id = fields.Many2one(
        "account.move.line", required=True, ondelete="restrict", index=True
    )
    budget_line_id = fields.Many2one(
        "ngo.budget.line", required=True, ondelete="restrict", index=True
    )
    commitment_id = fields.Many2one("ngo.funding.commitment", ondelete="restrict", index=True)
    original_id = fields.Many2one("ngo.funding.bill.attribution", ondelete="restrict", index=True)
    approved_by = fields.Many2one("res.users", required=True, readonly=True, ondelete="restrict")
    company_id = fields.Many2one(related="budget_line_id.company_id", store=True)
    currency_id = fields.Many2one(related="budget_line_id.currency_id", store=True)
    amount = fields.Monetary(compute="_compute_amount", store=True, currency_field="currency_id")

    _unique_move_line = models.Constraint(
        "UNIQUE(move_line_id)", "A vendor bill line can be attributed only once."
    )

    @api.model
    def action_attribute(self, move_line_id, budget_line_id, commitment_id=None, original_id=None):
        check_funding_approver(self.env)
        records = {"commitment_id": False, "original_id": False}
        for field, model, value, required in (
            ("move_line_id", "account.move.line", move_line_id, True),
            ("budget_line_id", "ngo.budget.line", budget_line_id, True),
            ("commitment_id", "ngo.funding.commitment", commitment_id, False),
            ("original_id", self._name, original_id, False),
        ):
            if value is None and not required:
                continue
            if type(value) is not int or value <= 0:
                raise ValidationError(self.env._("Attribution links must be record IDs."))
            record = self.env[model].browse(value).exists()
            if not record:
                raise AccessError(self.env._("An attribution source is unavailable."))
            record.check_access("read")
            records[field] = value

        # Sources have been checked under the actor's rights. Elevate creation only.
        context = {
            key: value for key, value in self.env.context.items() if not key.startswith("default_")
        }
        self.sudo().with_context(context).create({**records, "approved_by": self.env.uid})
        return True

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(self.env._("Use the bill attribution action."))
        allocations = (
            self.env["ngo.budget.line"]
            .browse([vals["budget_line_id"] for vals in vals_list if vals.get("budget_line_id")])
            .allocation_id
        )
        allocations._lock()
        return super().create(vals_list)

    def _has_matching_sources(self):
        self.ensure_one()
        line = self.move_line_id
        budget = self.budget_line_id
        commitment = self.commitment_id
        if (
            line.display_type != "product"
            or line.account_id.account_type not in EXPENSE_TYPES
            or line.company_id != budget.company_id
            or line.currency_id != budget.currency_id
            or (commitment and commitment.budget_line_id != budget)
            or (line.purchase_line_id and line.purchase_line_id != commitment.purchase_line_id)
        ):
            return False
        if line.move_id.move_type == "in_invoice":
            return not self.original_id
        original = self.original_id
        source = original.move_line_id
        return (
            line.move_id.move_type == "in_refund"
            and original.budget_line_id == budget
            and original.commitment_id == commitment
            and source.move_id.move_type == "in_invoice"
            and source.company_id == line.company_id
            and source.currency_id == line.currency_id
            and source.partner_id.commercial_partner_id == line.partner_id.commercial_partner_id
            and (
                not line.move_id.reversed_entry_id
                or line.move_id.reversed_entry_id == source.move_id
            )
        )

    @api.constrains("move_line_id", "budget_line_id", "commitment_id", "original_id")
    def _check_links(self):
        for attribution in self:
            budget = attribution.budget_line_id
            if (
                budget.state != "approved"
                or not budget.approved_on
                or budget.allocation_id.state != "approved"
            ):
                raise ValidationError(self.env._("Attribution requires an approved budget line."))
            if not attribution._has_matching_sources():
                raise ValidationError(
                    self.env._("Bill, funding, and original credit links must match.")
                )

    @api.depends(
        "move_line_id.parent_state",
        "move_line_id.price_total",
        "move_line_id.move_id.move_type",
        "move_line_id.company_id",
        "move_line_id.currency_id",
        "move_line_id.display_type",
        "move_line_id.account_id.account_type",
        "move_line_id.purchase_line_id",
        "move_line_id.partner_id.commercial_partner_id",
        "move_line_id.move_id.reversed_entry_id",
        "original_id.move_line_id.parent_state",
        "original_id.move_line_id.move_id.move_type",
        "original_id.move_line_id.partner_id.commercial_partner_id",
        "original_id.move_line_id.company_id",
        "original_id.move_line_id.currency_id",
    )
    def _compute_amount(self):
        for attribution in self:
            line = attribution.move_line_id
            attribution.amount = 0.0
            if line.parent_state == "posted" and attribution._has_matching_sources():
                if line.move_id.move_type == "in_invoice":
                    attribution.amount = line.price_total
                elif attribution.original_id.move_line_id.parent_state == "posted":
                    attribution.amount = -line.price_total

    def write(self, vals):
        raise UserError(self.env._("Bill attribution records cannot be changed."))

    @api.ondelete(at_uninstall=False)
    def _unlink_retained_attribution(self):
        raise UserError(self.env._("Bill attribution records cannot be deleted."))
