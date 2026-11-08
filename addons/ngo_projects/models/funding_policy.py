"""One transaction protocol for all funding capacity and identity mutations."""

from odoo import api, models


class NgoFundingPolicy(models.AbstractModel):
    _name = "ngo.funding.policy"
    _description = "NGO Funding Transaction Policy"

    @api.model
    def _lock(self, grant_ids=(), project_ids=(), allocation_ids=()):
        # Capacity checks span siblings. Lock in a single deterministic order and
        # update parent revisions so stale repeatable-read snapshots must retry.
        # These parameterized SQL statements only lock/increment private revisions;
        # business changes and all authorization remain in the ORM callers.
        self.env.flush_all()
        steps = (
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
    def _lock_parents(self, grants=(), projects=()):
        allocations = self._allocations(grants, projects)
        self._lock(
            set(grants) | set(allocations.mapped("grant_id").ids),
            set(projects) | set(allocations.mapped("project_id").ids),
            allocations.ids,
        )
        return allocations
