from odoo import api, models
from odoo.exceptions import AccessError, ValidationError

from ..domain.availability import available
from .access import NGO_VIEWER


class NgoBudgetAvailability(models.AbstractModel):
    _name = "ngo.budget.availability"
    _description = "Read-only NGO Budget Availability"

    @api.model
    def get_availability(self, grant_ids=(), project_ids=(), line_ids=(), category_ids=()):
        user = self.env.user
        if user.share or not user.has_group(NGO_VIEWER):
            raise AccessError(self.env._("Only NGO Project Viewers can read budget availability."))
        domain = [
            ("state", "=", "approved"),
            ("approved_by", "!=", False),
            ("approved_on", "!=", False),
            ("allocation_id.state", "=", "approved"),
            ("company_id", "=", self.env.company.id),
        ]
        for field, ids in (
            ("grant_id", grant_ids),
            ("project_id", project_ids),
            ("id", line_ids),
            ("category_id", category_ids),
        ):
            if not isinstance(ids, (list, tuple)) or any(
                type(value) is not int or value <= 0 for value in ids
            ):
                raise ValidationError(self.env._("Budget filters must be lists of record IDs."))
            if ids:
                domain.append((field, "in", list(ids)))

        lines = self.env["ngo.budget.line"].search_fetch(domain, ["amount", "currency_id"])
        if not lines:
            return {"lines": {}, "totals": {}}
        open_by_line, actual_by_line = self._open_by_line(lines), self._actual_by_line(lines)
        result = {"lines": {}, "totals": {}}
        for line in lines:
            currency = line.currency_id
            budget = currency.round(line.amount)
            open_total = currency.round(open_by_line.get(line.id, 0.0))
            actual = currency.round(actual_by_line.get(line.id, 0.0))
            values = {
                "budget": budget,
                "open": open_total,
                "actual": actual,
                "available": currency.round(available(budget, actual, open_total)),
            }
            result["lines"][line.id] = values
            total = result["totals"].setdefault(currency.id, dict.fromkeys(values, 0.0))
            for measure, value in values.items():
                total[measure] += value
        for currency in lines.currency_id:
            amounts = result["totals"][currency.id]
            for measure in amounts:
                amounts[measure] = currency.round(amounts[measure])
        return result

    @api.model
    def _open_by_line(self, lines):
        return {}

    @api.model
    def _actual_by_line(self, lines):
        return {}
