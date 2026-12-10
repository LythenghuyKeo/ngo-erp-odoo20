"""Grant overrides to add expense request blocking guards."""

from odoo import _, fields, models
from odoo.exceptions import UserError


class Grant(models.Model):
    _inherit = "ngo.grant"

    def _transition(self, action, audit_prefix):
        """Override to add guard against closing grants with draft expense requests."""
        if action == "close":
            self._guard_close_with_draft_expenses()
        return super()._transition(action, audit_prefix)

    def _guard_close_with_draft_expenses(self):
        """Reject closing if draft expenses exist for this grant."""
        # Narrow privileged reads enforce blockers without exposing hidden expense details.
        for grant in self:
            if (
                self.env["ngo.expense.request"]
                .sudo()
                .search_count([("grant_id", "=", grant.id), ("state", "=", "draft")], limit=1)
            ):
                raise UserError(
                    _(
                        "Cannot close this grant while draft expense requests exist. "
                        "Delete or resolve the draft expenses first."
                    )
                )

    def write(self, vals):
        """Add guards for company, currency and period changes."""
        if any(key in vals for key in ("company_id", "currency_id")):
            self._guard_identity_change_with_draft_expenses()
        if any(key in vals for key in ("start_date", "end_date")):
            self._guard_period_change_with_grant_only_drafts(vals)
        return super().write(vals)

    def _guard_identity_change_with_draft_expenses(self):
        """Reject company or currency changes if draft expenses exist."""
        # Narrow privileged reads enforce blockers without exposing hidden expense details.
        for grant in self:
            if (
                self.env["ngo.expense.request"]
                .sudo()
                .search_count([("grant_id", "=", grant.id), ("state", "=", "draft")], limit=1)
            ):
                raise UserError(
                    _(
                        "Cannot change grant company or currency while draft expense requests exist. "
                        "Delete or resolve the draft expenses first."
                    )
                )

    def _guard_period_change_with_grant_only_drafts(self, vals):
        """Reject date changes if a grant-only draft would fall outside the new period."""
        # Narrow privileged reads enforce blockers without exposing hidden expense details.
        for grant in self:
            new_start = fields.Date.to_date(vals.get("start_date", grant.start_date))
            new_end = fields.Date.to_date(vals.get("end_date", grant.end_date))

            grant_only_drafts = (
                self.env["ngo.expense.request"]
                .sudo()
                .search(
                    [
                        ("grant_id", "=", grant.id),
                        ("state", "=", "draft"),
                        ("project_id", "=", False),
                    ]
                )
            )

            for draft in grant_only_drafts:
                if not new_start or not new_end or not (new_start <= draft.expense_date <= new_end):
                    raise UserError(
                        _(
                            "Cannot change grant period while draft expense requests "
                            "would fall outside the new period. "
                            "Delete or resolve the draft expense first."
                        )
                    )
