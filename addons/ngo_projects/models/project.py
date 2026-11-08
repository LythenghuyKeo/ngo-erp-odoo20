"""NGO registry extension; ordinary Odoo projects retain native behavior."""

import math

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.project_rules import normalize_code, validate_dates
from .access import NGO_MANAGER, NGO_VIEWER, is_ngo_manager


class ProjectProject(models.Model):
    _inherit = "project.project"

    is_ngo_project = fields.Boolean(copy=True, index=True)
    ngo_code = fields.Char(copy=False, index=True, groups=NGO_VIEWER)
    ngo_state = fields.Selection(
        [
            ("draft", "Draft"),
            ("active", "Active"),
            ("on_hold", "On Hold"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        readonly=True,
        copy=False,
        groups=NGO_VIEWER,
    )
    ngo_budget_amount = fields.Monetary(currency_field="currency_id", groups=NGO_VIEWER, copy=False)
    allocation_ids = fields.One2many(
        "ngo.project.grant.allocation",
        "project_id",
        readonly=True,
        copy=False,
        groups=NGO_VIEWER,
    )
    ngo_funded_amount = fields.Monetary(
        compute="_compute_ngo_funding",
        currency_field="currency_id",
        groups=NGO_VIEWER,
    )
    ngo_remaining_amount = fields.Monetary(
        compute="_compute_ngo_funding",
        currency_field="currency_id",
        groups=NGO_VIEWER,
    )
    ngo_funding_revision = fields.Integer(readonly=True, copy=False)

    _ngo_code_unique = models.Constraint(
        "UNIQUE(company_id, ngo_code)", "NGO project code must be unique within its company."
    )

    @api.depends("allocation_ids.amount", "allocation_ids.state", "ngo_budget_amount")
    def _compute_ngo_funding(self):
        for project in self:
            approved = project.allocation_ids.filtered(lambda a: a.state == "approved")
            project.ngo_funded_amount = sum(approved.mapped("amount"))
            project.ngo_remaining_amount = project.ngo_budget_amount - project.ngo_funded_amount

    def _inverse_company_id(self):
        ordinary = self.filtered(lambda project: not project.is_ngo_project)
        super(ProjectProject, ordinary)._inverse_company_id()
        # Native inverse writes analytic company even when unchanged, requiring
        # unrelated analytic edit rights. NGO targets were explicitly validated;
        # no analytic ownership mutation is needed, and shared accounts stay shared.
        for project in self - ordinary:
            project._check_target_company(
                project.company_id.id, project.account_id.id, project.partner_id.id
            )

    def _check_ngo_editor(self):
        if not self or self.env.su:
            return
        if not is_ngo_manager(self.env) or any(p.user_id != self.env.user for p in self):
            raise AccessError(
                self.env._("Only assigned NGO Project Managers can edit NGO projects.")
            )

    @api.model
    def _check_target_company(self, company_id, account_id=False, partner_id=False):
        company = self.env["res.company"].browse(company_id)
        for model, record_id in (
            ("account.analytic.account", account_id),
            ("res.partner", partner_id),
        ):
            record = self.env[model].browse(record_id)
            if record and record.company_id and record.company_id != company:
                raise ValidationError(
                    self.env._("NGO project relations must belong to its company or be shared.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        values_list = []
        for vals in vals_list:
            values = dict(vals)
            ngo = values.get(
                "is_ngo_project", self.env.context.get("default_is_ngo_project", False)
            )
            if "ngo_funding_revision" in values or "allocation_ids" in values:
                raise AccessError(self.env._("Funding links and revisions use their own workflow."))
            if ngo:
                if not self.env.su and not is_ngo_manager(self.env):
                    raise AccessError(
                        self.env._("Only NGO Project Managers can create NGO projects.")
                    )
                company = values.get("company_id", self.env.context.get("default_company_id"))
                if not company:
                    raise ValidationError(self.env._("NGO projects require an explicit company."))
                values["company_id"] = company
                # Resolve context/ir.default relations before validation and source
                # synchronization; native defaults must not create unprotected links.
                effective = self.default_get(
                    [
                        "partner_id",
                        "account_id",
                        "user_id",
                        "date_start",
                        "date",
                        "ngo_budget_amount",
                    ]
                )
                for field, value in effective.items():
                    values.setdefault(field, value)
                self._check_target_company(
                    company, values.get("account_id"), values.get("partner_id")
                )
                values["ngo_code"] = normalize_code(
                    values.get("ngo_code", self.env.context.get("default_ngo_code"))
                )
                if (
                    values.get("ngo_state", self.env.context.get("default_ngo_state", "draft"))
                    != "draft"
                ):
                    raise UserError(self.env._("NGO project activation is deferred in this phase."))
                values["ngo_state"] = "draft"
                try:
                    validate_dates(
                        fields.Date.to_date(values.get("date_start")),
                        fields.Date.to_date(values.get("date")),
                    )
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
            else:
                for field in ("ngo_code", "ngo_state", "ngo_budget_amount"):
                    values.pop(field, None)
            values["ngo_funding_revision"] = 0
            values_list.append(values)
        clean_context = {
            k: v
            for k, v in self.env.context.items()
            if k
            not in {
                "default_allocation_ids",
                "default_ngo_code",
                "default_ngo_state",
                "default_ngo_budget_amount",
                "default_ngo_funding_revision",
            }
        }
        self = self.with_context(clean_context)
        ngo_values = [
            v
            for v in values_list
            if v.get("is_ngo_project", self.env.context.get("default_is_ngo_project"))
        ]
        if ngo_values:
            self.env["ngo.funding.policy"]._lock(
                company_ids=[v["company_id"] for v in ngo_values],
                partner_ids=[v["partner_id"] for v in ngo_values if v.get("partner_id")],
                account_ids=[v["account_id"] for v in ngo_values if v.get("account_id")],
                user_ids=[
                    v.get("user_id", self.env.context.get("default_user_id", self.env.uid))
                    for v in ngo_values
                    if v.get("user_id", self.env.context.get("default_user_id", self.env.uid))
                ],
            )
        projects = super().create(values_list)
        ngo_projects = projects.filtered("is_ngo_project")
        ngo_projects._check_ngo_editor()
        ngo_projects._validate_ngo()
        return projects

    def write(self, vals):
        if {"allocation_ids", "ngo_funding_revision"}.intersection(vals):
            raise AccessError(self.env._("Funding links and revisions use their own workflow."))
        if "ngo_state" in vals:
            raise UserError(self.env._("NGO project activation is deferred in this phase."))
        self.check_access("write")
        current = self.filtered("is_ngo_project")
        current._check_ngo_editor()
        target_ngo = bool(vals.get("is_ngo_project"))
        if target_ngo:
            self._check_ngo_editor()
        policy = self.env["ngo.funding.policy"]
        allocations = policy._lock_parents(
            projects=(self if target_ngo else current).ids,
            company_ids=[vals["company_id"]] if vals.get("company_id") else (),
            partner_ids=[vals["partner_id"]] if vals.get("partner_id") else (),
            account_ids=[vals["account_id"]] if vals.get("account_id") else (),
            user_ids=[vals["user_id"]] if vals.get("user_id") else (),
        )
        old_companies = {p.id: p.company_id.id for p in current}
        if allocations and vals.get("is_ngo_project") is False:
            raise UserError(self.env._("Linked NGO projects cannot become ordinary projects."))
        values = dict(vals)
        if vals.get("is_ngo_project") is False:
            values.update({"ngo_code": False, "ngo_budget_amount": 0})
        elif (
            not target_ngo
            and (self - current)
            and {"ngo_code", "ngo_budget_amount"}.intersection(vals)
        ):
            raise ValidationError(
                self.env._("Convert the project to NGO scope before setting NGO fields.")
            )
        if "ngo_code" in values:
            values["ngo_code"] = normalize_code(values["ngo_code"]) or False
        for project in self if target_ngo else current:
            self._check_target_company(
                values.get("company_id", project.company_id.id),
                values.get("account_id", project.account_id.id),
                values.get("partner_id", project.partner_id.id),
            )
            try:
                validate_dates(
                    fields.Date.to_date(values.get("date_start", project.date_start)),
                    fields.Date.to_date(values.get("date", project.date)),
                )
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        result = super().write(values)
        updated = self.filtered("is_ngo_project")
        updated._validate_ngo()
        if any(p.company_id.id != old_companies[p.id] for p in current if p.allocation_ids):
            raise UserError(self.env._("A linked project's company cannot change."))
        allocations._validate_integrity()
        return result

    def _validate_ngo(self):
        for project in self:
            if (
                not project.company_id
                or not normalize_code(project.ngo_code)
                or not project.name.strip()
            ):
                raise ValidationError(self.env._("NGO projects require company, code and name."))
            if not self.env.su and project.company_id not in self.env.companies:
                raise AccessError(self.env._("The NGO project company is not permitted."))
            if not math.isfinite(project.ngo_budget_amount) or project.ngo_budget_amount < 0:
                raise ValidationError(self.env._("Project budget must be finite and nonnegative."))
            manager = project.user_id
            if manager and (
                manager.share
                or not manager.active
                or project.company_id not in manager.company_ids
                or not manager.has_group(NGO_MANAGER)
            ):
                raise ValidationError(
                    self.env._("Assign an active NGO Project Manager in the project company.")
                )
            if (
                project.account_id.company_id
                and project.account_id.company_id != project.company_id
            ):
                raise ValidationError(
                    self.env._("Analytic account and NGO project companies must match.")
                )
            if (
                project.partner_id.company_id
                and project.partner_id.company_id != project.company_id
            ):
                raise ValidationError(self.env._("Customer and NGO project companies must match."))
            try:
                validate_dates(project.date_start, project.date)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    def copy_data(self, default=None):
        default = dict(default or {})
        if self.filtered("is_ngo_project") and not normalize_code(default.get("ngo_code")):
            raise UserError(
                self.env._("Supply a new NGO project code when copying or using a template.")
            )
        values_list = super().copy_data(default)
        for project, values in zip(self, values_list):
            if project.is_ngo_project:
                values.pop("allocation_ids", None)
                values.pop("ngo_funding_revision", None)
                values["ngo_state"] = "draft"
                values["is_ngo_project"] = True
                values["ngo_budget_amount"] = default.get(
                    "ngo_budget_amount", project.ngo_budget_amount
                )
        return values_list

    def unlink(self):
        if self.filtered("is_ngo_project"):
            raise AccessError(
                self.env._("Archive NGO projects to preserve their registry and funding history.")
            )
        return super().unlink()

    def action_ngo_activate(self):
        self.check_access("write")
        self._check_ngo_editor()
        raise UserError(
            self.env._(
                "Project activation is deferred; funding allocations do not authorize spending."
            )
        )

    def action_view_allocations(self):
        self.ensure_one()
        self.check_access("read")
        return self.env["ngo.project.grant.allocation"]._window_action("project_id", self.id)
