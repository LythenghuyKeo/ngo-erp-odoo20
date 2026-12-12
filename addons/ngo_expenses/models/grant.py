"""Grant overrides to add expense request blocking guards."""

from odoo import _, fields, models
from odoo.exceptions import UserError

from ..domain.expense_rules import FUNDING_GUARD_STATES


class Grant(models.Model):
    _inherit = "ngo.grant"

    def _transition(self, action, audit_prefix):
        """Override to keep grants open while expense requests need resolution."""
        if action == "close":
            self._guard_close_with_open_expenses()
        return super()._transition(action, audit_prefix)

    def _guard_close_with_open_expenses(self):
        """Reject closing if unresolved expense requests exist for this grant."""
        # Narrow privileged reads enforce blockers without exposing hidden request details.
        for grant in self:
            self.env["ngo.funding.policy"]._lock_parents(grants=[grant.id])
            if (
                self.env["ngo.expense.request"]
                .sudo()
                .search_count(
                    [
                        ("grant_id", "=", grant.id),
                        ("state", "in", FUNDING_GUARD_STATES),
                    ],
                    limit=1,
                )
            ):
                raise UserError(
                    _(
                        "Cannot close this grant while unresolved expense requests exist. "
                        "Resolve the requests first."
                    )
                )

    def write(self, vals):
        """Add guards for company, currency and period changes."""
        if any(key in vals for key in ("company_id", "currency_id")):
            self._guard_identity_change_with_open_expenses()
        if any(key in vals for key in ("start_date", "end_date")):
            self._guard_period_change_with_grant_only_expenses(vals)
        return super().write(vals)

    def _guard_identity_change_with_open_expenses(self):
        """Reject company or currency changes if unresolved requests exist."""
        # Narrow privileged reads enforce blockers without exposing hidden request details.
        for grant in self:
            self.env["ngo.funding.policy"]._lock_parents(grants=[grant.id])
            if (
                self.env["ngo.expense.request"]
                .sudo()
                .search_count(
                    [
                        ("grant_id", "=", grant.id),
                        ("state", "in", FUNDING_GUARD_STATES),
                    ],
                    limit=1,
                )
            ):
                raise UserError(
                    _(
                        "Cannot change grant company or currency while unresolved expense "
                        "requests exist. Resolve the requests first."
                    )
                )

    def _guard_period_change_with_grant_only_expenses(self, vals):
        """Reject date changes if a grant-only request would fall outside the new period."""
        # Narrow privileged reads enforce blockers without exposing hidden request details.
        for grant in self:
            self.env["ngo.funding.policy"]._lock_parents(grants=[grant.id])
            new_start = fields.Date.to_date(vals.get("start_date", grant.start_date))
            new_end = fields.Date.to_date(vals.get("end_date", grant.end_date))

            grant_only_expenses = (
                self.env["ngo.expense.request"]
                .sudo()
                .search(
                    [
                        ("grant_id", "=", grant.id),
                        ("state", "in", FUNDING_GUARD_STATES),
                        ("project_id", "=", False),
                    ]
                )
            )

            for expense in grant_only_expenses:
                if (
                    not new_start
                    or not new_end
                    or not (new_start <= expense.expense_date <= new_end)
                ):
                    raise UserError(
                        _(
                            "Cannot change grant period while an unresolved expense request "
                            "would fall outside the new period. Resolve the request first."
                        )
                    )
