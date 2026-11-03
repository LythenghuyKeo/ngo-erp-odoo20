"""Private transaction helpers. No client context flag bypasses funding guards."""

from odoo.exceptions import AccessError, ValidationError

VIEWER = "ngo_projects.group_ngo_viewer"
MANAGER = "ngo_projects.group_ngo_manager"
APPROVER = "ngo_projects.group_funding_approver"


def require_role(env, role):
    if not env.su and not env.user.has_group(role):
        raise AccessError("You do not have the required NGO funding role.")


def lock_funding(env, grant_ids=(), project_ids=()):
    """Lock grants then projects, ordered by ID, before every funding mutation.

    Updating the revision is essential: under PostgreSQL repeatable read a
    waiting transaction must serialize/retry instead of using a stale snapshot
    of child allocations. Odoo's request transaction retry handles that error.
    SQL is limited to fixed parent tables and authorized callers' parent IDs.
    """
    env.flush_all()
    for model, table, ids in (
        ("ngo.grant", "ngo_grant", grant_ids),
        ("project.project", "project_project", project_ids),
    ):
        ids = sorted(set(ids))
        if not ids:
            continue
        env.cr.execute(f"SELECT id FROM {table} WHERE id = ANY(%s) ORDER BY id FOR UPDATE", [ids])
        env.cr.execute(
            f"UPDATE {table} SET ngo_funding_revision = ngo_funding_revision + 1 "
            "WHERE id = ANY(%s)",
            [ids],
        )
        env[model].browse(ids).invalidate_recordset()


def approved_allocations(env, domain):
    # Private invariant checks must include hidden and archived records. Public
    # totals use caller access instead; no privileged values are returned by RPC.
    return (
        env["ngo.project.grant.allocation"]
        .sudo()
        .with_context(active_test=False)
        .search([("state", "=", "approved"), *domain])
    )


def validate_totals(env, grants, projects):
    for grant in grants.sudo():
        rows = approved_allocations(env, [("grant_id", "=", grant.id)])
        if grant.currency_id.compare_amounts(sum(rows.mapped("amount")), grant.amount) > 0:
            raise ValidationError("Approved allocations exceed the grant amount.")
        rows._validate_approved()
    for project in projects.sudo():
        rows = approved_allocations(env, [("project_id", "=", project.id)])
        if (
            project.currency_id.compare_amounts(
                sum(rows.mapped("amount")), project.ngo_budget_amount
            )
            > 0
        ):
            raise ValidationError("Approved allocations exceed the project budget.")
        rows._validate_approved()
        if project.is_ngo_project and project.ngo_state in ("active", "on_hold") and not rows:
            raise ValidationError("An active or on-hold NGO project needs approved funding.")
