"""Company ownership and parent funding invariants for existing NGO grants."""

from odoo import api, fields, models
from odoo.addons.ngo_grants.models.grant import is_grant_manager
from odoo.exceptions import AccessError, UserError, ValidationError

from .access import NGO_VIEWER

GRANT_VIEWER = "ngo_grants.group_grant_viewer"


class NgoGrant(models.Model):
    _inherit = "ngo.grant"

    # No schema default: the installer's company is not historical evidence.
    company_id = fields.Many2one("res.company", index=True, ondelete="restrict")
    allocation_ids = fields.One2many(
        "ngo.project.grant.allocation",
        "grant_id",
        readonly=True,
        copy=False,
        groups=NGO_VIEWER,
    )
    ngo_allocated_amount = fields.Monetary(
        compute="_compute_ngo_allocation",
        currency_field="currency_id",
        groups=NGO_VIEWER,
    )
    ngo_remaining_amount = fields.Monetary(
        compute="_compute_ngo_allocation",
        currency_field="currency_id",
        groups=NGO_VIEWER,
    )
    ngo_funding_revision = fields.Integer(readonly=True, copy=False)
    schedule_ids = fields.One2many(
        "ngo.funding.schedule",
        "grant_id",
        readonly=True,
        copy=False,
        groups=GRANT_VIEWER,
    )
    receipt_ids = fields.One2many(
        "ngo.funding.receipt",
        "grant_id",
        readonly=True,
        copy=False,
        groups=GRANT_VIEWER,
    )
    funding_expected_total = fields.Monetary(
        compute="_compute_funding_totals",
        currency_field="currency_id",
        groups=GRANT_VIEWER,
        help="Sum of planned donor installments. A forecast, never received cash or spending authority.",
    )
    funding_received_total = fields.Monetary(
        compute="_compute_funding_totals",
        currency_field="currency_id",
        groups=GRANT_VIEWER,
        help="Sum of received, non-reversed donor receipts. Does not raise spending authority.",
    )
    funding_outstanding = fields.Monetary(
        compute="_compute_funding_totals",
        currency_field="currency_id",
        groups=GRANT_VIEWER,
        help="Grant award minus received funding, floored at zero.",
    )

    @api.depends("allocation_ids.amount", "allocation_ids.state", "amount")
    def _compute_ngo_allocation(self):
        for grant in self:
            grant.ngo_allocated_amount = sum(
                grant.allocation_ids.filtered(lambda a: a.state == "approved").mapped("amount")
            )
            grant.ngo_remaining_amount = grant.amount - grant.ngo_allocated_amount

    @api.depends(
        "schedule_ids.amount",
        "schedule_ids.state",
        "receipt_ids.amount",
        "receipt_ids.state",
        "amount",
        "currency_id",
    )
    def _compute_funding_totals(self):
        for grant in self:
            grant.funding_expected_total = sum(
                grant.schedule_ids.filtered(lambda s: s.state == "planned").mapped("amount")
            )
            received = sum(
                grant.receipt_ids.filtered(lambda r: r.state == "received").mapped("amount")
            )
            grant.funding_received_total = received
            outstanding = grant.amount - received
            grant.funding_outstanding = (
                outstanding if grant.currency_id.compare_amounts(outstanding, 0) > 0 else 0.0
            )

    @api.model_create_multi
    def create(self, vals_list):
        values_list = []
        for vals in vals_list:
            values = dict(vals)
            if {"allocation_ids", "ngo_funding_revision"}.intersection(values):
                raise AccessError(self.env._("Funding links and revisions use their own workflow."))
            company = values.get(
                "company_id", self.env.context.get("default_company_id", self.env.company.id)
            )
            if not company:
                raise ValidationError(self.env._("New grants require an explicit company."))
            values["company_id"] = company
            if "donor_id" not in values:
                values["donor_id"] = self.default_get(["donor_id"]).get("donor_id")
            values["ngo_funding_revision"] = 0
            values_list.append(values)
        self = self.with_context(
            {k: v for k, v in self.env.context.items() if k != "default_allocation_ids"}
        )
        donor_ids = {
            v.get("donor_id", self.env.context.get("default_donor_id")) for v in values_list
        }
        self.env["ngo.funding.policy"]._lock(
            company_ids={v["company_id"] for v in values_list},
            partner_ids=donor_ids - {None, False},
        )
        grants = super().create(values_list)
        grants._validate_funding_company()
        return grants

    def write(self, vals):
        self.check_access("write")
        if {"allocation_ids", "ngo_funding_revision"}.intersection(vals):
            raise AccessError(self.env._("Funding links and revisions use their own workflow."))
        relevant = {"amount", "donor_id", "currency_id", "company_id", "start_date", "end_date"}
        allocations = (
            self.env["ngo.funding.policy"]._lock_parents(
                grants=self.ids,
                company_ids=[vals["company_id"]] if vals.get("company_id") else (),
                partner_ids=[vals["donor_id"]] if vals.get("donor_id") else (),
            )
            if relevant.intersection(vals)
            else self.env["ngo.project.grant.allocation"]
        )
        if "company_id" in vals:
            if not self.env.su and not is_grant_manager(self.env):
                raise AccessError(self.env._("Only Grant Managers can assign grant companies."))
            if not vals["company_id"]:
                raise ValidationError(self.env._("A grant's assigned company cannot be cleared."))
            if any(g.company_id.id != vals["company_id"] for g in allocations.mapped("grant_id")):
                raise UserError(self.env._("A linked grant's company cannot change."))
        if {"donor_id", "currency_id"}.intersection(vals) and allocations.filtered("ever_approved"):
            raise UserError(
                self.env._("Funded donor and currency identity cannot change after approval.")
            )
        result = super().write(vals)
        self._validate_funding_company()
        allocations._validate_integrity()
        return result

    def _validate_funding_company(self):
        for grant in self:
            if grant.company_id:
                if not self.env.su and grant.company_id not in self.env.companies:
                    raise AccessError(self.env._("The grant company is not permitted."))
                if grant.donor_id.company_id and grant.donor_id.company_id != grant.company_id:
                    raise ValidationError(
                        self.env._(
                            "Donor and grant companies must match or the donor must be shared."
                        )
                    )

    def _transition(self, action, audit_prefix):
        self.env["ngo.funding.policy"]._lock_parents(grants=self.ids)
        return super()._transition(action, audit_prefix)

    def action_view_allocations(self):
        self.ensure_one()
        self.check_access("read")
        return self.env["ngo.project.grant.allocation"]._window_action("grant_id", self.id)
