"""Odoo ORM adapter for the NGO grant domain."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.donor_rules import check_donor_eligibility
from ..domain.grant_rules import next_grant_state, validate_agreement, validate_grant

GRANT_MANAGER_GROUP = "ngo_grants.group_grant_manager"
GRANT_APPROVER_GROUP = "ngo_grants.group_grant_approver"
AUDIT_FIELDS = frozenset(
    f"{operation}_{suffix}"
    for operation in ("submitted", "approved", "returned", "closed")
    for suffix in ("by", "on")
) | {"legacy_approval"}
REVIEWED_FIELDS = frozenset(
    {
        "donor_id",
        "amount",
        "currency_id",
        "start_date",
        "end_date",
        "agreement_reference",
        "funding_terms",
        "reporting_frequency",
    }
)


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
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("active", "Active"),
            ("closed", "Closed"),
        ],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    submitted_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    submitted_on = fields.Datetime(readonly=True, copy=False)
    approved_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    approved_on = fields.Datetime(readonly=True, copy=False)
    returned_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    returned_on = fields.Datetime(readonly=True, copy=False)
    closed_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    closed_on = fields.Datetime(readonly=True, copy=False)
    legacy_approval = fields.Boolean(
        string="Legacy Approval",
        readonly=True,
        copy=False,
        help="Active or closed before the approval workflow; historical approver/time unknown.",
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
        self.check_access("create")
        defaults = self.default_get(["state"])
        normalized = []
        for vals in vals_list:
            if AUDIT_FIELDS.intersection(vals):
                raise AccessError(self.env._("Grant audit fields are managed by the workflow."))
            if vals.get("state", defaults.get("state", "draft")) != "draft":
                raise UserError(self.env._("New grants must start in draft and be submitted."))
            values = self._normalize_agreement_values(vals)
            # Explicit values override client-supplied default_* context keys and ir.default.
            values.update(dict.fromkeys(AUDIT_FIELDS, False))
            values["state"] = "draft"
            normalized.append(values)
        grants = super().create(normalized)
        grants._check_donor_eligibility()
        return grants

    def write(self, vals):
        self.check_access("write")
        if AUDIT_FIELDS.intersection(vals):
            raise AccessError(self.env._("Grant audit fields are managed by the workflow."))
        if "state" in vals:
            raise UserError(self.env._("Use the grant workflow actions to change status."))
        if REVIEWED_FIELDS.intersection(vals):
            self._check_reviewed_terms_editable()
        vals = self._normalize_agreement_values(vals)
        reassigned = self.browse()
        if "donor_id" in vals:
            # Only a newly assigned donor is checked, so grants keep a donor that was later
            # deactivated or archived.
            reassigned = self.filtered(lambda grant: grant.donor_id.id != vals["donor_id"])
        result = super().write(vals)
        reassigned._check_donor_eligibility()
        return result

    def _check_reviewed_terms_editable(self):
        if any(grant.state != "draft" and not grant.legacy_approval for grant in self):
            raise UserError(self.env._("Return the grant to draft before changing reviewed terms."))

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

    def action_submit(self):
        self._check_manager_access()
        return self._transition("submit", "submitted")

    def action_approve(self):
        self._check_approver_access()
        return self._transition("approve", "approved")

    def action_return(self):
        self._check_approver_access()
        return self._transition("return", "returned")

    def action_activate(self):
        """Compatibility entry point: approval still requires submission and Approver."""
        return self.action_approve()

    def action_close(self):
        self._check_manager_access()
        return self._transition("close", "closed")

    def _transition(self, action, audit_prefix):
        self.check_access("write")
        target = None
        # Validate the entire batch before writing any row, including agreement data.
        for grant in self:
            try:
                target = next_grant_state(grant.state, action)
            except ValueError as exc:
                raise UserError(str(exc)) from exc
        if action in {"submit", "approve"}:
            self._check_agreement_complete()
        if not self:
            return True
        # Private RPC-inaccessible boundary; no context flag, sudo or permission bypass.
        # Every action writes this row. Stale concurrent writes must retry under Odoo's
        # repeatable-read transaction isolation, including simultaneous term edits.
        return super().write(
            {
                "state": target,
                f"{audit_prefix}_by": self.env.uid,
                f"{audit_prefix}_on": fields.Datetime.now(),
            }
        )

    def _check_approver_access(self):
        if not self.env.user.has_group(GRANT_APPROVER_GROUP):
            raise AccessError(self.env._("Only Grant Approvers can approve or return grants."))

    def _check_manager_access(self):
        if not is_grant_manager(self.env):
            raise AccessError(self.env._("Only Grant Managers can change a grant's status."))
