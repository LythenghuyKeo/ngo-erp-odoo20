"""Allocation overrides to add expense request blocking guards."""

from odoo import _, models
from odoo.exceptions import UserError


class Allocation(models.Model):
    _inherit = "ngo.project.grant.allocation"

    def _decide(self, action):
        """Override to add guard against cancelling/returning allocations with draft expenses."""
        if action in ("cancel", "return"):
            self._guard_cancel_return_with_draft_expenses()
        return super()._decide(action)

    def _guard_cancel_return_with_draft_expenses(self):
        """Reject cancel/return if draft expenses exist on the same grant/project."""
        for allocation in self:
            if allocation.state == "approved":
                if (
                    self.env["ngo.expense.request"]
                    .sudo()
                    .search_count(
                        [
                            ("grant_id", "=", allocation.grant_id.id),
                            ("project_id", "=", allocation.project_id.id),
                            ("state", "=", "draft"),
                        ],
                        limit=1,
                    )
                ):
                    raise UserError(
                        _(
                            "Cannot cancel or return this allocation while draft expense requests exist. "
                            "Delete or resolve the draft expenses first."
                        )
                    )
