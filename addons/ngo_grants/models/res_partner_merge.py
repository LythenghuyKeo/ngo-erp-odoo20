"""Keep donor master data when contacts are merged with Odoo's merge wizard."""

from odoo import models

from ..domain.donor_rules import DONOR_STATUS_ACTIVE


class BasePartnerMergeAutomaticWizard(models.TransientModel):
    _inherit = "base.partner.merge.automatic.wizard"

    def _merge(self, partner_ids, dst_partner=None, extra_checks=True):
        # sudo() only reads the donor flag of the contacts being merged; merging users may lack
        # the donor read group. Merging a donor moves its grants, so it needs a Grant Manager.
        partners = self.env["res.partner"].browse(partner_ids).exists()
        if partners.sudo().filtered("is_donor"):
            partners._check_donor_manager_access()
        sources = partners - dst_partner if dst_partner else partners
        # Native merge rewrites foreign keys without calling grant.write(). Only this
        # invariant check reads grants with sudo: even a contact no longer flagged as
        # donor may have reviewed grants. No privileged records or totals are returned.
        self.env["ngo.grant"].sudo().search(
            [
                ("donor_id", "in", sources.ids),
            ]
        )._check_reviewed_terms_editable()
        return super()._merge(partner_ids, dst_partner=dst_partner, extra_checks=extra_checks)

    def _update_values(self, src_partners, dst_partner):
        # Donor fields are copy=False, which the wizard skips; carry them over explicitly so
        # grants moved to dst_partner keep pointing at a donor.
        super()._update_values(src_partners, dst_partner)
        donors = (src_partners | dst_partner).sudo().filtered("is_donor")
        if not donors or dst_partner.sudo().is_donor:
            return
        active = donors.filtered(lambda p: p.donor_status == DONOR_STATUS_ACTIVE)
        source = (active or donors)[0]
        dst_partner.write(
            {
                "is_donor": True,
                "donor_type": source.donor_type,
                "donor_status": source.donor_status,
            }
        )
