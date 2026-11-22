"""Seed NGO-13 and verify NGO-17 on a disposable Odoo shell database only."""

import json
import os
from uuid import uuid4

KEY = "ngo17.upgrade.fixture"
FIELDS = ["allocation_id", "category_id", "amount", "state", "currency_id", "company_id"]


def seed(env):
    from odoo.tests.common import new_test_user

    token = uuid4().hex[:8]
    manager = new_test_user(
        env,
        login=f"ngo17_upgrade_manager_{token}",
        groups="ngo_projects.group_ngo_project_manager,ngo_grants.group_grant_approver,base.group_partner_manager",
    )
    approver = new_test_user(
        env,
        login=f"ngo17_upgrade_approver_{token}",
        groups="ngo_projects.group_funding_approver",
    )
    donor = env["res.partner"].create({"name": "Fictional upgrade donor", "is_donor": True})
    grant = (
        env["ngo.grant"]
        .with_user(manager)
        .create(
            {
                "name": "Fictional upgrade grant",
                "donor_id": donor.id,
                "amount": 100,
                "company_id": env.company.id,
                "currency_id": env.company.currency_id.id,
                "agreement_reference": "NGO17-UPGRADE",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )
    )
    grant.action_submit()
    grant.action_approve()
    project = (
        env["project.project"]
        .with_user(manager)
        .create(
            {
                "name": "Fictional upgrade project",
                "is_ngo_project": True,
                "ngo_code": f"UPGRADE17-{token}",
                "company_id": env.company.id,
                "user_id": manager.id,
                "ngo_budget_amount": 100,
                "date_start": "2026-01-01",
                "date": "2026-12-31",
            }
        )
    )
    allocation = (
        env["ngo.project.grant.allocation"]
        .with_user(manager)
        .create(
            {
                "grant_id": grant.id,
                "project_id": project.id,
                "amount": 100,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
            }
        )
    )
    allocation.with_user(approver).action_approve()
    lines = env["ngo.budget.line"]
    for index, (state, amount) in enumerate([("approved", 60), ("closed", 20), ("draft", 0)]):
        category = (
            env["ngo.budget.category"]
            .with_user(manager)
            .create(
                {
                    "code": f"UP{index}_{token}",
                    "name": "Upgrade category",
                    "description": "Fictional upgrade test",
                    "company_id": env.company.id,
                }
            )
        )
        lines |= (
            env["ngo.budget.line"]
            .with_user(manager)
            .create(
                {
                    "allocation_id": allocation.id,
                    "currency_id": allocation.currency_id.id,
                    "category_id": category.id,
                    "amount": amount,
                    "state": state,
                }
            )
        )
    env["ir.config_parameter"].create(
        {
            "key": KEY,
            "value": json.dumps(
                {
                    "lines": lines.read(FIELDS),
                    "allocation": allocation.id,
                    "approver": approver.id,
                }
            ),
        }
    )
    # Fixture harness only: separate upgrade processes must see these rows.
    env.cr.commit()
    print("NGO17_UPGRADE_SEED_OK")


def verify(env):
    from odoo.exceptions import UserError

    expected = json.loads(env["ir.config_parameter"].search([("key", "=", KEY)], limit=1).value)
    lines = env["ngo.budget.line"].browse([row["id"] for row in expected["lines"]])
    assert json.loads(json.dumps(lines.read(FIELDS))) == expected["lines"], (
        "Business identities/amounts/states changed"
    )
    held = lines.filtered(lambda line: line.state in {"approved", "closed"})
    draft = lines - held
    assert all(held.mapped("legacy_review_required")) and all(held.mapped("ever_approved"))
    assert not held.approved_by and not any(held.mapped("approved_on")) and not held.event_ids
    assert not draft.legacy_review_required and not draft.ever_approved
    allocation = env["ngo.project.grant.allocation"].browse(expected["allocation"])
    assert allocation.ngo_budgeted_amount == 80 and allocation.ngo_unbudgeted_amount == 20
    approver = env["res.users"].browse(expected["approver"])
    allocation = allocation.with_user(approver)
    allocation.write({"decision_reason": "Attempt parent withdrawal"})
    try:
        allocation.action_return_to_draft()
    except UserError:
        pass
    else:
        raise AssertionError("Parent withdrawal bypassed held budgets")
    held = held.with_user(approver)
    held.write({"decision_reason": "Reviewed current authority after upgrade"})
    held.action_review_legacy()
    assert not any(held.mapped("legacy_review_required"))
    assert len(held.event_ids) == 2 and all(held.event_ids.mapped("was_legacy"))
    assert held.approved_by == approver
    env.cr.rollback()
    print(
        "NGO17_UPGRADE_VERIFY_OK: identities preserved, legacy held, parent guarded, review audited"
    )


def main(env, phase):
    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use only a disposable ngo_test_* database")
    if phase not in {"seed", "verify"}:
        raise RuntimeError("Set NGO_BUDGET_UPGRADE_PHASE to seed or verify")
    {"seed": seed, "verify": verify}[phase](env)


if "env" in globals():
    main(globals()["env"], os.environ.get("NGO_BUDGET_UPGRADE_PHASE"))
elif __name__ == "__main__":
    raise SystemExit("Pipe to odoo shell with NGO_BUDGET_UPGRADE_PHASE set")
