"""Preserve pre-workflow active/closed grants without inventing approval evidence."""

from odoo import SUPERUSER_ID, api
from odoo.addons.ngo_grants.models.grant import NgoGrant


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    grants = env["ngo.grant"].search(
        [
            ("state", "in", ["active", "closed"]),
            ("legacy_approval", "=", False),
            ("approved_by", "=", False),
            ("approved_on", "=", False),
        ]
    )
    # Upgrade-only provenance backfill bypasses the workflow's client-write guard.
    # Preserve all states, IDs and business fields. Never use this in model actions.
    super(NgoGrant, grants).write({"legacy_approval": True})
