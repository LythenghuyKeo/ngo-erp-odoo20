"""Mark contacts already used as grant donors as donors (NGO-05).

Before 20.0.1.1.0 any contact could be a grant donor. Without this step those contacts would
not be eligible for new grants after the upgrade. Archived contacts stay archived; donor status
defaults to active and can be changed by a Grant Manager afterwards.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    donors = env["ngo.grant"].search([]).donor_id
    donors.filtered(lambda partner: not partner.is_donor).write({"is_donor": True})
