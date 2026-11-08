"""Odoo ORM adapter for the NGO grant domain."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.donor_rules import check_donor_eligibility
from ..domain.grant_rules import next_grant_state, validate_agreement, validate_grant

GRANT_MANAGER_GROUP = "ngo_grants.group_grant_manager"


def is_grant_manager(env):
    """Single source of truth for the Grant Manager role check."""
    return env.user.has_group(GRANT_MANAGER_GROUP)


class NgoGrant(models.Model):
    _name = "ngo.grant"
    _description = "NGO Grant"
    _order = "id desc"

    name = fields.Char(required=True)
    agreement_reference = fields.Char(string="Agreement Reference", index=True)
    funding_terms = fields.Text(string="Funding Terms")
    reporting_frequency = fields.Selection(
        [
            ("monthly", "Monthly"),
            ("quarterly", "Quarterly"),
            ("semiannual", "Every Six Months"),
            ("annual", "Annual"),
            ("on_request", "On Request"),
            ("none", "No Scheduled Reports"),
        ],
        string="Reporting Frequency",
    )
    agreement_document_count = fields.Integer(compute="_compute_agreement_document_count")
    # restrict: a donor referenced by grants cannot be deleted; archiving keeps the reference.
    donor_id = fields.Many2one(
        "res.partner",
        string="Donor",
        required=True,
        ondelete="restrict",
        domain="[('is_donor', '=', True), ('donor_status', '=', 'active')]",
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    start_date = fields.Date()
    end_date = fields.Date()
    state = fields.Selection(
        [("draft", "Draft"), ("active", "Active"), ("closed", "Closed")],
        default="draft",
        required=True,
    )

    @api.constrains("amount", "start_date", "end_date")
    def _check_grant_rules(self):
        for grant in self:
            try:
                validate_grant(grant.amount, grant.start_date, grant.end_date)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._normalize_agreement_values(vals) for vals in vals_list]
        grants = super().create(vals_list)
        grants._check_donor_eligibility()
        grants.filtered(lambda grant: grant.state == "active")._check_agreement_complete()
        return grants

    def write(self, vals):
        vals = self._normalize_agreement_values(vals)
        activating = self.browse()
        if vals.get("state") == "active":
            activating = self.filtered(lambda grant: grant.state != "active")
        reassigned = self.browse()
        if "donor_id" in vals:
            # Only a newly assigned donor is checked, so grants keep a donor that was later
            # deactivated or archived.
            reassigned = self.filtered(lambda grant: grant.donor_id.id != vals["donor_id"])
        result = super().write(vals)
        reassigned._check_donor_eligibility()
        activating._check_agreement_complete()
        return result

    def _normalize_agreement_values(self, vals):
        vals = dict(vals)
        if "agreement_reference" in vals:
            value = vals["agreement_reference"]
            vals["agreement_reference"] = str(value).strip() if value else False
            vals["agreement_reference"] = vals["agreement_reference"] or False
        return vals

    def _check_agreement_complete(self):
        for grant in self:
            try:
                validate_agreement(grant.agreement_reference, grant.start_date, grant.end_date)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    @api.depends_context("uid")
    def _compute_agreement_document_count(self):
        for grant in self:
            grant.agreement_document_count = self.env["ir.attachment"].search_count(
                [
                    ("res_model", "=", self._name),
                    ("res_id", "=", grant.id),
                    ("res_field", "=", False),
                ]
            )

    def action_view_agreement_documents(self):
        self.ensure_one()
        self.check_access("read")
        suffix = "" if is_grant_manager(self.env) else "_readonly"
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Agreement Documents"),
            "res_model": "ir.attachment",
            "view_mode": "list,form",
            "views": [
                (self.env.ref(f"ngo_grants.view_agreement_document_list{suffix}").id, "list"),
                (self.env.ref(f"ngo_grants.view_agreement_document_form{suffix}").id, "form"),
            ],
            "domain": [
                ("res_model", "=", self._name),
                ("res_id", "=", self.id),
                ("res_field", "=", False),
            ],
            "context": {
                "default_res_model": self._name,
                "default_res_id": self.id,
                "default_type": "binary",
                "default_public": False,
            },
        }

    def _check_donor_eligibility(self):
        # Grant writers are Grant Managers, who imply the donor read group, so no sudo() here.
        for grant in self:
            donor = grant.donor_id
            try:
                check_donor_eligibility(donor.is_donor, donor.donor_status, not donor.active)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    def action_activate(self):
        self._check_manager_access()
        for grant in self:
            try:
                grant.state = next_grant_state(grant.state, "activate")
            except ValueError as exc:
                raise UserError(str(exc)) from exc

    def action_close(self):
        self._check_manager_access()
        for grant in self:
            try:
                grant.state = next_grant_state(grant.state, "close")
            except ValueError as exc:
                raise UserError(str(exc)) from exc

    def _check_manager_access(self):
        if not is_grant_manager(self.env):
            raise AccessError(self.env._("Only Grant Managers can change a grant's status."))
