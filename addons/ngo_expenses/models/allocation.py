"""Allocation overrides to add expense request blocking guards."""

from odoo import _, models
from odoo.exceptions import UserError

from ..domain.expense_rules import FUNDING_GUARD_STATES


class Allocation(models.Model):
    _inherit = "ngo.project.grant.allocation"

    def _decide(self, action):
        """Override to preserve allocations while linked expenses need resolution."""
        if action in ("cancel", "return"):
            self._guard_cancel_return_with_open_expenses()
        return super()._decide(action)

    def _guard_cancel_return_with_open_expenses(self):
        """Reject cancel/return if unresolved expenses exist on the same grant/project."""
        for allocation in self:
            if allocation.state == "approved":
                allocation._lock()
                if (
                    self.env["ngo.expense.request"]
                    .sudo()
                    .search_count(
                        [
                            ("grant_id", "=", allocation.grant_id.id),
                            ("project_id", "=", allocation.project_id.id),
                            ("state", "in", FUNDING_GUARD_STATES),
                        ],
                        limit=1,
                    )
                ):
                    raise UserError(
                        _(
                            "Cannot cancel or return this allocation while unresolved expense "
                            "requests exist. Resolve the requests first."
                        )
                    )
