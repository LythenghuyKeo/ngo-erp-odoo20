from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Create commitments for orders confirmed under NGO-26, before commitments existed."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    orders = env["purchase.order"].search(
        [("ngo_expense_request_id", "!=", False), ("state", "in", ("purchase", "done"))]
    )
    orders._sync_ngo_commitments()
