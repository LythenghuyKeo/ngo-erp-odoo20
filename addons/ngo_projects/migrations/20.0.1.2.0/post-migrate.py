"""Retain unverified ceilings without inventing historical approval evidence."""

from odoo import SUPERUSER_ID, api
from odoo.addons.ngo_projects.models.budget import NgoBudgetLine


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    lines = env["ngo.budget.line"].search(
        [
            ("state", "in", ["approved", "closed"]),
            ("approved_by", "=", False),
            ("approved_on", "=", False),
        ]
    )
    # Upgrade-only provenance marking. No model action exposes this bypass.
    super(NgoBudgetLine, lines).write({"legacy_review_required": True, "ever_approved": True})
