from odoo import api, models


class NgoBudgetAvailability(models.AbstractModel):
    _inherit = "ngo.budget.availability"

    @api.model
    def _open_by_line(self, lines):
        return self._amounts_by_line(lines, "ngo.funding.commitment", "open_amount:sum")

    @api.model
    def _actual_by_line(self, lines):
        return self._amounts_by_line(lines, "ngo.funding.bill.attribution", "amount:sum")

    @api.model
    def _amounts_by_line(self, lines, model, aggregate):
        # Only aggregate IDs selected with the caller's budget-line permissions.
        # Never return the underlying purchase or accounting records.
        rows = (
            self.env[model]
            .sudo()
            ._read_group(
                [("budget_line_id", "in", lines.ids)],
                groupby=["budget_line_id"],
                aggregates=[aggregate],
            )
        )
        return {line.id: amount for line, amount in rows}
