"""Include active expense reservations in approved budget-line exposure."""

from odoo import api, models


class NgoBudgetAvailability(models.AbstractModel):
    _inherit = "ngo.budget.availability"

    @api.model
    def _open_by_line(self, lines):
        totals = super()._open_by_line(lines)
        # Reservations have restricted read access; aggregate only preselected budget lines.
        rows = (
            self.env["ngo.funding.reservation"]
            .sudo()
            ._read_group(
                [
                    ("budget_line_id", "in", lines.ids),
                    ("state", "=", "reserved"),
                ],
                groupby=["budget_line_id"],
                aggregates=["open_amount:sum"],
            )
        )
        for line, amount in rows:
            totals[line.id] = totals.get(line.id, 0.0) + amount
        return totals
