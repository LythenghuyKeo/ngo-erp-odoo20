"""One transaction protocol for all funding capacity and identity mutations."""

from odoo import api, models


class NgoFundingPolicy(models.AbstractModel):
    _name = "ngo.funding.policy"
    _description = "NGO Funding Transaction Policy"

    @api.model
    def _lock(
        self,
        grant_ids=(),
        project_ids=(),
        allocation_ids=(),
        company_ids=(),
        partner_ids=(),
        account_ids=(),
        user_ids=(),
    ):
        # Capacity checks span siblings. Lock in a single deterministic order and
        # update parent revisions so stale repeatable-read snapshots must retry.
        # These parameterized SQL statements only lock/increment private revisions;
        # business changes and all authorization remain in the ORM callers.
        self.env.flush_all()
        # Mutable source rows must participate even before a first association
        # exists. Otherwise an inverse search in a concurrent snapshot can be empty
        # and a company/donor/analytic/manager change could commit beside first-link
        # creation. Source identity precedes funding rows in one global lock order.
        grants = self.env["ngo.grant"].sudo().browse(sorted(set(grant_ids)))
        projects = self.env["project.project"].sudo().browse(sorted(set(project_ids)))
        partners = (
            self.env["res.partner"].sudo().browse(sorted(set(partner_ids)))
            | grants.donor_id
            | projects.partner_id
        )
        accounts = (
            self.env["account.analytic.account"].sudo().browse(sorted(set(account_ids)))
            | projects.account_id
        )
        users = self.env["res.users"].sudo().browse(sorted(set(user_ids))) | projects.user_id
        companies = (
            self.env["res.company"].sudo().browse(sorted(set(company_ids)))
            | grants.company_id
            | projects.company_id
            | partners.company_id
            | accounts.company_id
            | users.company_ids
        )
        source_steps = (
            (
                "res.company",
                companies.ids,
                "SELECT id FROM res_company WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE res_company SET ngo_identity_revision = COALESCE(ngo_identity_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
            (
                "res.partner",
                partners.ids,
                "SELECT id FROM res_partner WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE res_partner SET ngo_identity_revision = COALESCE(ngo_identity_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
            (
                "account.analytic.account",
                accounts.ids,
                "SELECT id FROM account_analytic_account WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE account_analytic_account SET ngo_identity_revision = COALESCE(ngo_identity_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
            (
                "res.users",
                users.ids,
                "SELECT id FROM res_users WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE res_users SET ngo_identity_revision = COALESCE(ngo_identity_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
        )
        steps = source_steps + (
            (
                "ngo.grant",
                grant_ids,
                "SELECT id FROM ngo_grant WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE ngo_grant SET ngo_funding_revision = COALESCE(ngo_funding_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
            (
                "project.project",
                project_ids,
                "SELECT id FROM project_project WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                "UPDATE project_project SET ngo_funding_revision = COALESCE(ngo_funding_revision, 0) + 1 WHERE id = ANY(%s)",
            ),
            (
                "ngo.project.grant.allocation",
                allocation_ids,
                "SELECT id FROM ngo_project_grant_allocation WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                None,
            ),
        )
        for model, ids, select, update in steps:
            ids = sorted(set(ids))
            if not ids:
                continue
            self.env.cr.execute(select, [ids])
            if update:
                self.env.cr.execute(update, [ids])
            self.env[model].browse(ids).invalidate_recordset()

    @api.model
    def _allocations(self, grant_ids=(), project_ids=()):
        from odoo.fields import Domain

        domains = []
        if grant_ids:
            domains.append(Domain("grant_id", "in", list(grant_ids)))
        if project_ids:
            domains.append(Domain("project_id", "in", list(project_ids)))
        # Integrity must include all siblings, even those hidden/archived for callers.
        # This privileged recordset is private and never returned by a public method.
        return (
            self.env["ngo.project.grant.allocation"]
            .sudo()
            .with_context(active_test=False)
            .search(Domain.OR(domains) if domains else Domain.FALSE)
        )

    @api.model
    def _lock_parents(self, grants=(), projects=(), **sources):
        allocations = self._allocations(grants, projects)
        self._lock(
            set(grants) | set(allocations.mapped("grant_id").ids),
            set(projects) | set(allocations.mapped("project_id").ids),
            allocations.ids,
            **sources,
        )
        return allocations
