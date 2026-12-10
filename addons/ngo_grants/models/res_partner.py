"""Donor master data on Odoo contacts (`res.partner`)."""

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain

from ..domain.donor_rules import (
    DONOR_STATUS_ACTIVE,
    DONOR_STATUS_INACTIVE,
    duplicate_match_key,
    duplicate_match_pattern,
)
from .grant import is_grant_manager

# Donor fields and their defaults; a contact with any other value is a donor record.
DONOR_FIELD_DEFAULTS = {"is_donor": False, "donor_type": False, "donor_status": DONOR_STATUS_ACTIVE}
DONOR_FIELDS = frozenset(DONOR_FIELD_DEFAULTS)
# Contact fields that, on a donor, affect grant eligibility or duplicate matching.
DONOR_IDENTITY_FIELDS = frozenset({"active", "name", "email", "vat"})
DUPLICATE_MATCH_FIELDS = ("name", "email", "vat")
DUPLICATE_LIMIT = 20
DONOR_READ_GROUP = "ngo_grants.group_grant_viewer"


class ResPartner(models.Model):
    _inherit = "res.partner"

    # Child addresses created inline must not inherit the Donors menu's default_is_donor.
    child_ids = fields.One2many(context={"active_test": False, "default_is_donor": False})
    is_donor = fields.Boolean(
        string="Donor",
        default=DONOR_FIELD_DEFAULTS["is_donor"],
        copy=False,
        groups=DONOR_READ_GROUP,
    )
    donor_type = fields.Selection(
        [
            ("individual", "Individual"),
            ("foundation", "Foundation"),
            ("corporate", "Corporate"),
            ("government", "Government"),
            ("multilateral", "Multilateral Agency"),
            ("other", "Other"),
        ],
        copy=False,
        groups=DONOR_READ_GROUP,
    )
    donor_status = fields.Selection(
        [(DONOR_STATUS_ACTIVE, "Active"), (DONOR_STATUS_INACTIVE, "Inactive")],
        default=DONOR_FIELD_DEFAULTS["donor_status"],
        copy=False,
        groups=DONOR_READ_GROUP,
        help="Only active donors can be newly assigned to grants.",
    )
    donor_duplicate_ids = fields.Many2many(
        "res.partner",
        string="Potential Duplicate Donors",
        compute="_compute_donor_duplicate_ids",
        # Keep archived duplicates visible when the field is read.
        context={"active_test": False},
        groups=DONOR_READ_GROUP,
        help="Other donors, including archived ones, with the same name, email or tax ID. "
        "Records are never merged automatically.",
    )
    can_edit_donor = fields.Boolean(compute="_compute_can_edit_donor")

    @api.depends_context("uid")
    def _compute_can_edit_donor(self):
        # Saving a contact also needs the Contacts Creation right.
        self.can_edit_donor = is_grant_manager(self.env) and self.env.user.has_group(
            "base.group_partner_manager"
        )

    @api.depends("is_donor", "name", "email", "vat", "commercial_partner_id")
    def _compute_donor_duplicate_ids(self):
        self.donor_duplicate_ids = False
        donors = self.filtered("is_donor")
        patterns = {
            (field_name, pattern)
            for partner in donors
            for field_name in DUPLICATE_MATCH_FIELDS
            if (pattern := duplicate_match_pattern(partner[field_name]))
        }
        if not patterns:
            return
        # One query for the whole batch. Archived donors are included so they can be
        # reactivated instead of re-created (as Odoo's own tax ID duplicate check does).
        candidates = self.with_context(active_test=False).search(
            Domain.OR(Domain(field_name, "=ilike", pattern) for field_name, pattern in patterns)
            & Domain("is_donor", "=", True)
        )
        for partner in donors:
            keys = {
                (field_name, key)
                for field_name in DUPLICATE_MATCH_FIELDS
                if (key := duplicate_match_key(partner[field_name]))
            }
            # _origin: during form edits the record has a NewId. Contacts of the same
            # organization, including the record itself, share its tax ID and are excluded.
            commercial = partner.commercial_partner_id._origin
            partner.donor_duplicate_ids = candidates.filtered(
                lambda c: (
                    c.commercial_partner_id != commercial
                    and c != partner._origin
                    and any((f, duplicate_match_key(c[f])) in keys for f in DUPLICATE_MATCH_FIELDS)
                )
            )[:DUPLICATE_LIMIT]

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        # Check the stored result, not vals: defaults may also come from context keys.
        # sudo() only reads the donor flags of the records just created by this call, because
        # users without the donor read group cannot read these fields themselves.
        if partners.sudo().filtered(
            lambda p: any(p[name] != default for name, default in DONOR_FIELD_DEFAULTS.items())
        ):
            self._check_donor_manager_access()
        return partners

    def write(self, vals):
        if DONOR_FIELDS & vals.keys():
            self._check_donor_manager_access()
        elif DONOR_IDENTITY_FIELDS & vals.keys() and self.sudo().filtered("is_donor"):
            # sudo() only reads the donor flag of the records being written.
            self._check_donor_manager_access()
        return super().write(vals)

    def _check_donor_manager_access(self):
        if self.env.su:
            return
        if not is_grant_manager(self.env):
            raise AccessError(self.env._("Only Grant Managers can maintain donor information."))
