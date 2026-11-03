import math

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .funding import VIEWER, lock_funding, validate_totals


class NgoGrant(models.Model):
    _inherit = "ngo.grant"

    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    allocation_ids = fields.One2many(
        "ngo.project.grant.allocation", "grant_id", copy=False, groups=VIEWER
    )
    allocated_amount = fields.Monetary(
        compute="_compute_allocations", compute_sudo=False, groups=VIEWER
    )
    unallocated_amount = fields.Monetary(
        compute="_compute_allocations", compute_sudo=False, groups=VIEWER
    )
    ngo_funding_revision = fields.Integer(default=0, copy=False, groups="base.group_no_one")

    @api.depends_context("uid", "company")
    @api.depends("amount", "allocation_ids.amount", "allocation_ids.state")
    def _compute_allocations(self):
        for grant in self:
            rows = self.env["ngo.project.grant.allocation"].search(
                [("grant_id", "=", grant.id), ("state", "=", "approved")]
            )
            # A viewer with partial project visibility must not receive a
            # deceptively complete grant balance. Report no balance instead.
            hidden = self.env["ngo.project.grant.allocation"].sudo().search_count(
                [("grant_id", "=", grant.id), ("state", "=", "approved")]
            ) != len(rows)
            if hidden:
                raise AccessError(
                    "Full grant funding totals require access to all funded projects."
                )
            grant.allocated_amount = sum(rows.mapped("amount"))
            grant.unallocated_amount = grant.amount - grant.allocated_amount

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault("state", "draft")
            if "ngo_funding_revision" in vals:
                raise AccessError("Funding revision is managed by the server.")
            if vals.get("state", "draft") != "draft":
                raise ValidationError("Create grants in draft first.")
        grants = super().create(vals_list)
        grants._validate_company()
        return grants

    def _validate_company(self):
        for grant in self:
            if not grant.company_id or (
                not self.env.su and grant.company_id not in self.env.companies
            ):
                raise AccessError("Select an enabled company for the grant.")
            if not math.isfinite(grant.amount):
                raise ValidationError("Grant amount must be finite.")

    def write(self, vals):
        self.check_access("write")
        if "ngo_funding_revision" in vals:
            raise AccessError("Funding revision is managed by the server.")
        rows = (
            self.env["ngo.project.grant.allocation"].sudo().search([("grant_id", "in", self.ids)])
        )
        lock_funding(self.env, self.ids, rows.project_id.ids)
        if "state" in vals:
            self._check_manager_access()
            for grant in self:
                if vals["state"] != grant.state and (grant.state, vals["state"]) not in {
                    ("draft", "active"),
                    ("active", "closed"),
                }:
                    raise UserError("Invalid grant transition.")
        if rows.filtered("approved_on") and {"donor_id", "company_id", "currency_id"} & vals.keys():
            for grant in self:
                if any(
                    getattr(grant, key).id != vals[key]
                    for key in ("donor_id", "company_id", "currency_id")
                    if key in vals
                ):
                    raise ValidationError(
                        "Donor, company and currency are frozen after funding approval."
                    )
        result = super().write(vals)
        self._validate_company()
        rows._validate_links()
        validate_totals(self.env, self, rows.project_id)
        return result

    def copy(self, default=None):
        default = dict(default or {}, state="draft", allocation_ids=False)
        return super().copy(default)

    def unlink(self):
        if (
            self.env["ngo.project.grant.allocation"]
            .sudo()
            .search_count([("grant_id", "in", self.ids)])
        ):
            raise UserError("Grants with allocation history cannot be deleted.")
        return super().unlink()
