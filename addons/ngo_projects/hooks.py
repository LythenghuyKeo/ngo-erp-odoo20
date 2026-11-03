"""Explicit ownership backfill before the company field becomes required."""

import json

from odoo.exceptions import UserError


def pre_init_hook(env):
    env.cr.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'ngo_grant' AND column_name = 'company_id'"
    )
    has_company = bool(env.cr.fetchone())
    env.cr.execute(
        "SELECT id FROM ngo_grant WHERE company_id IS NULL"
        if has_company
        else "SELECT id FROM ngo_grant"
    )
    grant_ids = {row[0] for row in env.cr.fetchall()}
    if not grant_ids:
        return
    raw = env["ir.config_parameter"].sudo().get_str("ngo_projects.grant_company_map", "{}")
    try:
        mapping = json.loads(raw)
        if not isinstance(mapping, dict):
            raise ValueError
        mapping = {int(key): int(value) for key, value in mapping.items()}
    except (ValueError, TypeError, AttributeError) as exc:
        raise UserError(
            "Grant company mapping must be a JSON object of grant IDs to company IDs."
        ) from exc
    companies = set(env["res.company"].sudo().with_context(active_test=False).search([]).ids)
    if not grant_ids.issubset(mapping) or any(mapping[g] not in companies for g in grant_ids):
        raise UserError(
            "Before installing NGO Projects, set ngo_projects.grant_company_map "
            "to an explicit JSON mapping for every existing unassigned grant, "
            'for example {"12": 1}. No ownership is inferred from the installer.'
        )
    # Reviewed installation migration only: the ORM field does not exist yet.
    env.cr.execute("ALTER TABLE ngo_grant ADD COLUMN IF NOT EXISTS company_id integer")
    for grant_id in sorted(grant_ids):
        env.cr.execute(
            "UPDATE ngo_grant SET company_id = %s WHERE id = %s AND company_id IS NULL",
            [mapping[grant_id], grant_id],
        )
