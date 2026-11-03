import math

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import html2plaintext

from .funding import (
    APPROVER,
    MANAGER,
    VIEWER,
    approved_allocations,
    lock_funding,
    require_role,
    validate_totals,
)

TRANSITIONS = {
    "draft": {"active", "cancelled"},
    "active": {"on_hold", "closed"},
    "on_hold": {"active", "closed", "cancelled"},
    "closed": set(),
    "cancelled": set(),
}


class ProjectProject(models.Model):
    _inherit = "project.project"

    is_ngo_project = fields.Boolean(default=False, copy=True)
    ngo_code = fields.Char(index=True, copy=False, groups=VIEWER)
    ngo_state = fields.Selection(
        [
            ("draft", "Draft"),
            ("active", "Active"),
            ("on_hold", "On Hold"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        required=True,
        default="draft",
        copy=False,
        tracking=True,
        groups=VIEWER,
    )
    ngo_budget_amount = fields.Monetary(
        currency_field="currency_id", groups=VIEWER, tracking=True, copy=False
    )
    ngo_allocation_ids = fields.One2many(
        "ngo.project.grant.allocation", "project_id", copy=False, groups=VIEWER
    )
    ngo_funded_amount = fields.Monetary(
        compute="_compute_ngo_funding",
        compute_sudo=False,
        currency_field="currency_id",
        groups=VIEWER,
    )
    ngo_funding_gap = fields.Monetary(
        compute="_compute_ngo_funding",
        compute_sudo=False,
        currency_field="currency_id",
        groups=VIEWER,
    )
    ngo_funding_revision = fields.Integer(default=0, copy=False, groups="base.group_no_one")

    _ngo_code_unique = models.Constraint(
        "UNIQUE(company_id, ngo_code)", "Project code must be unique within the company."
    )

    @api.depends_context("uid", "company")
    @api.depends("ngo_budget_amount", "ngo_allocation_ids.amount", "ngo_allocation_ids.state")
    def _compute_ngo_funding(self):
        for project in self:
            rows = self.env["ngo.project.grant.allocation"].search(
                [("project_id", "=", project.id), ("state", "=", "approved")]
            )
            project.ngo_funded_amount = sum(rows.mapped("amount"))
            project.ngo_funding_gap = project.ngo_budget_amount - project.ngo_funded_amount

    def _check_ngo_editor(self):
        require_role(self.env, MANAGER)
        if not self.env.su and not self.env.user.has_group(APPROVER):
            if any(p.user_id != self.env.user for p in self):
                raise AccessError("Only the assigned NGO project manager may edit this project.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "ngo_funding_revision" in vals:
                raise AccessError("Funding revision is managed by the server.")
            code = vals.get("ngo_code", self.env.context.get("default_ngo_code"))
            if "ngo_code" in vals or code is not None:
                vals["ngo_code"] = (code or "").strip().upper() or False
            if vals.get("is_ngo_project", self.env.context.get("default_is_ngo_project", False)):
                vals["is_ngo_project"] = True
                require_role(self.env, MANAGER)
                vals.setdefault("company_id", self.env.company.id)
                vals.setdefault("user_id", self.env.uid)
                vals.setdefault("ngo_state", "draft")
                if vals.get("ngo_state", "draft") != "draft":
                    raise ValidationError("Create NGO projects in draft first.")
                if vals.get("ngo_allocation_ids"):
                    raise ValidationError("Save the draft project before adding funding.")
                if not self.env.su and not self.env.user.has_group(APPROVER):
                    if vals["user_id"] != self.env.uid:
                        raise AccessError("Managers may create only their own NGO projects.")
        projects = super().create(vals_list)
        projects._validate_ngo()
        return projects

    def write(self, vals):
        if "ngo_funding_revision" in vals:
            raise AccessError("Funding revision is managed by the server.")
        ngo = self.sudo().filtered("is_ngo_project").with_env(self.env)
        if vals.get("is_ngo_project"):
            ngo = self
        if ngo:
            ngo.check_access("write")
            ngo._check_ngo_editor()
            rows = (
                self.env["ngo.project.grant.allocation"]
                .sudo()
                .search([("project_id", "in", ngo.ids)])
            )
            lock_funding(self.env, rows.grant_id.ids, ngo.ids)
            companies_before = {p.id: p.company_id.id for p in ngo}
            if rows and ("company_id" in vals or vals.get("is_ngo_project") is False):
                if (
                    any(p.company_id.id != vals.get("company_id", p.company_id.id) for p in ngo)
                    or vals.get("is_ngo_project") is False
                ):
                    raise ValidationError("Allocated projects cannot change company or NGO scope.")
            if "ngo_state" in vals:
                for project in ngo:
                    if (
                        vals["ngo_state"] != project.ngo_state
                        and vals["ngo_state"] not in TRANSITIONS[project.ngo_state]
                    ):
                        raise UserError("Invalid NGO project transition.")
            if not self.env.su and not self.env.user.has_group(APPROVER):
                if any(p.ngo_state != "draft" for p in ngo) and set(vals) - {
                    "ngo_state",
                    "active",
                    "message_main_attachment_id",
                }:
                    raise AccessError("Only funding approvers may amend an activated NGO project.")
                if "user_id" in vals and vals["user_id"] != self.env.uid:
                    raise AccessError("Only funding approvers may reassign an NGO project.")
            if "stage_id" in vals:
                stage = self.env["project.project.stage"].browse(vals["stage_id"])
                for project in ngo:
                    state = vals.get("ngo_state", project.ngo_state)
                    if bool(stage.fold) != (state in ("closed", "cancelled")):
                        raise ValidationError(
                            "Change the NGO lifecycle before changing a closing stage."
                        )
        vals = dict(vals)
        if "ngo_code" in vals:
            vals["ngo_code"] = (vals["ngo_code"] or "").strip().upper() or False
        result = super().write(vals)
        self._validate_ngo()
        if ngo:
            if rows and any(p.company_id.id != companies_before[p.id] for p in ngo):
                raise ValidationError(
                    "Allocated projects cannot change company, including through analytics or customers."
                )
            rows._validate_links()
            if vals.get("ngo_state") == "active":
                for project in ngo:
                    if not approved_allocations(
                        self.env,
                        [("project_id", "=", project.id), ("grant_id.state", "=", "active")],
                    ):
                        raise ValidationError("Activation requires funding from an active grant.")
            validate_totals(self.env, rows.grant_id, ngo)
        return result

    def _validate_ngo(self):
        for project in self.sudo().filtered("is_ngo_project"):
            if not project.company_id or not project.ngo_code or not project.name.strip():
                raise ValidationError("NGO projects require a company, code and meaningful name.")
            if project.company_id.id not in self.env.companies.ids and not self.env.su:
                raise AccessError("The project company is not enabled for this user.")
            if project.stage_id.fold and project.ngo_state not in ("closed", "cancelled"):
                raise ValidationError(
                    "A folded stage requires a closed or cancelled NGO lifecycle."
                )
            if (
                not math.isfinite(project.ngo_budget_amount)
                or project.currency_id.compare_amounts(project.ngo_budget_amount, 0) < 0
            ):
                raise ValidationError("Project budget cannot be negative.")
            if project.ngo_state in ("active", "on_hold", "closed"):
                manager = project.user_id
                if (
                    not manager
                    or not manager.active
                    or manager.share
                    or project.company_id not in manager.company_ids
                ):
                    raise ValidationError(
                        "Assign an active internal manager in the project company."
                    )
                if (
                    not project.date_start
                    or not project.date
                    or not html2plaintext(project.description or "").strip()
                ):
                    raise ValidationError(
                        "Activation requires a description, start date and end date."
                    )
                if project.currency_id.compare_amounts(project.ngo_budget_amount, 0) <= 0:
                    raise ValidationError("Activation requires a positive project budget.")

    def action_ngo_activate(self):
        return self.write({"ngo_state": "active"})

    def action_ngo_hold(self):
        return self.write({"ngo_state": "on_hold"})

    def action_ngo_close(self):
        return self.write({"ngo_state": "closed"})

    def action_ngo_cancel(self):
        return self.write({"ngo_state": "cancelled"})

    def copy(self, default=None):
        self.ensure_one()
        default = dict(default or {})
        if self.is_ngo_project:
            if not default.get("ngo_code"):
                raise UserError("Supply a new NGO project code when copying a project.")
            default.update(ngo_state="draft", ngo_allocation_ids=False)
        return super().copy(default)

    def unlink(self):
        if (
            self.env["ngo.project.grant.allocation"]
            .sudo()
            .search_count([("project_id", "in", self.ids)])
        ):
            raise UserError("Projects with allocation history cannot be deleted.")
        return super().unlink()


class ProjectStage(models.Model):
    _inherit = "project.project.stage"

    def write(self, vals):
        self.check_access("write")
        if "fold" in vals:
            projects = (
                self.env["project.project"]
                .sudo()
                .with_context(active_test=False)
                .search([("is_ngo_project", "=", True), ("stage_id", "in", self.ids)])
            )
            if any(
                bool(vals["fold"]) != (p.ngo_state in ("closed", "cancelled")) for p in projects
            ):
                raise ValidationError("This stage change conflicts with NGO project lifecycles.")
        return super().write(vals)


class FundingCompany(models.Model):
    _inherit = "res.company"

    def write(self, vals):
        if "currency_id" in vals:
            self.check_access("write")
            changed = self.filtered(lambda c: c.currency_id.id != vals["currency_id"])
            if changed and self.env["ngo.project.grant.allocation"].sudo().search_count(
                [("company_id", "in", changed.ids)]
            ):
                raise ValidationError(
                    "Company currency cannot change while funding allocation history exists."
                )
        return super().write(vals)
