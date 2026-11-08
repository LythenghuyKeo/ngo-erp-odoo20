"""Guard native mutations which can otherwise bypass project/grant adapters."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class ResPartner(models.Model):
    _inherit = "res.partner"

    ngo_identity_revision = fields.Integer(default=0, readonly=True, copy=False)

    def write(self, vals):
        if "ngo_identity_revision" in vals:
            raise AccessError(self.env._("Identity revision is server-managed."))
        if "company_id" in vals:
            self.check_access("write")
            # Cross-model integrity read only; contacts users may lack NGO roles.
            # Never return these grant/project records or their funding information.
            grants = self.env["ngo.grant"].sudo().search([("donor_id", "in", self.ids)])
            projects = (
                self.env["project.project"]
                .sudo()
                .with_context(active_test=False)
                .search(
                    [
                        ("is_ngo_project", "=", True),
                        ("partner_id", "in", self.ids),
                    ]
                )
            )
            self.env["ngo.funding.policy"]._lock_parents(
                grants=grants.ids,
                projects=projects.ids,
                partner_ids=self.ids,
                company_ids=[vals["company_id"]] if vals.get("company_id") else (),
            )
            company = vals["company_id"]
            if company and (
                any(g.company_id and g.company_id.id != company for g in grants)
                or any(p.company_id.id != company for p in projects)
            ):
                raise ValidationError(
                    self.env._("Contact company would conflict with an NGO grant or project.")
                )
        return super().write(vals)


class AccountAnalyticAccount(models.Model):
    _inherit = "account.analytic.account"

    ngo_identity_revision = fields.Integer(default=0, readonly=True, copy=False)

    def write(self, vals):
        if "ngo_identity_revision" in vals:
            raise AccessError(self.env._("Identity revision is server-managed."))
        if "company_id" in vals:
            self.check_access("write")
            # Native Project recomputes company from the analytic account, outside
            # project.write(). Check only the invariant and expose no linked data.
            projects = (
                self.env["project.project"]
                .sudo()
                .with_context(active_test=False)
                .search(
                    [
                        ("is_ngo_project", "=", True),
                        ("account_id", "in", self.ids),
                    ]
                )
            )
            self.env["ngo.funding.policy"]._lock_parents(
                projects=projects.ids,
                account_ids=self.ids,
                company_ids=[vals["company_id"]] if vals.get("company_id") else (),
            )
            if vals["company_id"] and any(p.company_id.id != vals["company_id"] for p in projects):
                raise ValidationError(
                    self.env._("Analytic account company would change NGO project ownership.")
                )
        return super().write(vals)


class ResCompany(models.Model):
    _inherit = "res.company"

    ngo_identity_revision = fields.Integer(default=0, readonly=True, copy=False)

    def write(self, vals):
        if "ngo_identity_revision" in vals:
            raise AccessError(self.env._("Identity revision is server-managed."))
        if "currency_id" in vals:
            self.check_access("write")
            # Retained funding cannot silently change denomination, including
            # cancelled history. This sudo read is an integrity predicate only.
            allocations = (
                self.env["ngo.project.grant.allocation"]
                .sudo()
                .search(
                    [
                        ("company_id", "in", self.ids),
                    ]
                )
            )
            self.env["ngo.funding.policy"]._lock(
                allocations.grant_id.ids,
                allocations.project_id.ids,
                allocations.ids,
                company_ids=self.ids,
            )
            if any(a.company_id.currency_id.id != vals["currency_id"] for a in allocations):
                raise UserError(
                    self.env._("Company currency changes require a separate funding migration.")
                )
        return super().write(vals)


class ResUsers(models.Model):
    _inherit = "res.users"

    ngo_identity_revision = fields.Integer(default=0, readonly=True, copy=False)

    def write(self, vals):
        if "ngo_identity_revision" in vals:
            raise AccessError(self.env._("Identity revision is server-managed."))
        projects = self.env["project.project"]
        if {"active", "company_ids", "share", "group_ids", "groups_id"}.intersection(vals):
            self.check_access("write")
            # Validate assigned managers after native user/group changes. No linked
            # project data is returned to the user administrator.
            projects = (
                projects.sudo()
                .with_context(active_test=False)
                .search(
                    [
                        ("is_ngo_project", "=", True),
                        ("user_id", "in", self.ids),
                    ]
                )
            )
            self.env["ngo.funding.policy"]._lock_parents(projects=projects.ids, user_ids=self.ids)
        result = super().write(vals)
        projects._validate_ngo()
        return result


class BasePartnerMergeAutomaticWizard(models.TransientModel):
    _inherit = "base.partner.merge.automatic.wizard"

    def _merge(self, partner_ids, dst_partner=None, extra_checks=True):
        source_ids = set(partner_ids) - set(dst_partner.ids if dst_partner else ())
        # Native merge updates grant FKs without grant.write. These privileged
        # checks return generic errors only, never donor/funding records.
        grants = self.env["ngo.grant"].sudo().search([("donor_id", "in", list(source_ids))])
        projects = (
            self.env["project.project"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("is_ngo_project", "=", True),
                    ("partner_id", "in", list(source_ids)),
                ]
            )
        )
        if projects:
            projects.with_env(self.env).check_access("write")
            projects.with_env(self.env)._check_ngo_editor()
        lock_partner_ids = set(partner_ids) | set(dst_partner.ids if dst_partner else ())
        allocations = self.env["ngo.funding.policy"]._lock_parents(
            grants=grants.ids,
            projects=projects.ids,
            partner_ids=lock_partner_ids,
        )
        source_grant_ids = set(grants.ids)
        if allocations.filtered(lambda a: a.ever_approved and a.grant_id.id in source_grant_ids):
            raise UserError(self.env._("Previously funded donor identity cannot be merged away."))
        if grants or projects:
            if not dst_partner:
                raise UserError(self.env._("Choose an explicit destination for NGO donor merges."))
            if dst_partner.company_id and any(
                p.company_id != dst_partner.company_id for p in projects
            ):
                raise ValidationError(
                    self.env._("Destination customer company conflicts with an NGO project.")
                )
            if dst_partner.company_id and any(
                g.company_id and g.company_id != dst_partner.company_id for g in grants
            ):
                raise ValidationError(
                    self.env._("Destination donor and grant companies must match.")
                )
        return super()._merge(partner_ids, dst_partner=dst_partner, extra_checks=extra_checks)


class ProjectTask(models.Model):
    _inherit = "project.task"

    @api.model
    def _check_ngo_target(self, project_id):
        project = self.env["project.project"].browse(project_id)
        # Use a narrow read of the classification flag to select authorization;
        # no NGO fields or privileged project are returned.
        if project.sudo().is_ngo_project:
            project.check_access("write")
            project._check_ngo_editor()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._check_ngo_target(
                vals.get("project_id", self.env.context.get("default_project_id"))
            )
        tasks = super().create(vals_list)
        for task in tasks:
            task._check_ngo_target(task.project_id.id)
        return tasks

    def write(self, vals):
        if "project_id" in vals:
            self._check_ngo_target(vals["project_id"])
        return super().write(vals)


class ResGroups(models.Model):
    _inherit = "res.groups"

    def _lock_ngo_managers(self, structural=False):
        # Group-side membership/implied changes bypass res.users.write(). These
        # integrity-only reads never return user/project data outside this method.
        projects = (
            self.env["project.project"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("is_ngo_project", "=", True),
                    ("user_id", "!=", False),
                ]
            )
        )
        users = (
            self.env["res.users"].sudo().with_context(active_test=False).search([])
            if structural
            else self.sudo().user_ids | projects.user_id
        )
        self.env["ngo.funding.policy"]._lock_parents(projects=projects.ids, user_ids=users.ids)
        return projects

    def write(self, vals):
        projects = self.env["project.project"]
        if {"user_ids", "implied_ids"}.intersection(vals):
            self.check_access("write")
            projects = self._lock_ngo_managers(structural="implied_ids" in vals)
        result = super().write(vals)
        projects._validate_ngo()
        return result

    def unlink(self):
        self.check_access("unlink")
        projects = self._lock_ngo_managers(structural=True)
        result = super().unlink()
        projects._validate_ngo()
        return result
