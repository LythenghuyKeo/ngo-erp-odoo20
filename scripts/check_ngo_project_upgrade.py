"""Rehearse NGO-11 installation and update through disposable ``odoo shell``.

Run seed against baseline Project + NGO Grants, verify after installing NGO
Projects, then verify_update after upgrading both NGO addons. Only this fixture
harness commits; application methods never own transactions.
"""

import json
import os

SEED_KEY = "ngo11.upgrade_seed"
VERIFIED_KEY = "ngo11.upgrade_verified"
GRANT_FIELDS = [
    "name",
    "donor_id",
    "amount",
    "currency_id",
    "state",
    "agreement_reference",
    "funding_terms",
    "reporting_frequency",
    "start_date",
    "end_date",
    "submitted_by",
    "submitted_on",
    "approved_by",
    "approved_on",
    "closed_by",
    "closed_on",
]
PROJECT_FIELDS = ["name", "user_id", "company_id", "date_start", "date", "active"]
ALLOCATION_FIELDS = [
    "grant_id",
    "project_id",
    "company_id",
    "currency_id",
    "amount",
    "date_start",
    "date_end",
    "state",
    "ever_approved",
    "approved_by",
    "approved_on",
]
EVENT_FIELDS = [
    "allocation_id",
    "action",
    "actor_id",
    "decided_on",
    "reason",
    "amount",
    "currency_id",
    "date_start",
    "date_end",
]


def snapshot(records, names):
    return json.loads(json.dumps(records.read(names), default=str))


def load(env, key):
    value = env["ir.config_parameter"].search([("key", "=", key)], limit=1).value
    if not value:
        raise RuntimeError(f"Missing disposable upgrade fixture: {key}")
    return json.loads(value)


def seed(env):
    from odoo.tests.common import new_test_user

    if "is_ngo_project" in env["project.project"]._fields:
        raise RuntimeError("Seed with baseline Project + NGO Grants, before NGO Projects")
    if env["ir.config_parameter"].search_count([("key", "=", SEED_KEY)]):
        raise RuntimeError("Fixture already exists; use another disposable database")
    manager = new_test_user(
        env, login="upgrade11_grant_manager", groups="ngo_grants.group_grant_approver"
    )
    donor = env["res.partner"].create({"name": "NGO11 Upgrade Donor", "is_donor": True})
    grants = env["ngo.grant"]
    for state in ("draft", "active", "closed"):
        grant = (
            env["ngo.grant"]
            .with_user(manager)
            .create(
                {
                    "name": f"NGO11 Legacy {state}",
                    "donor_id": donor.id,
                    "amount": 1234.56,
                    "agreement_reference": "NGO11-LEGACY",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                    "funding_terms": "Preserve existing award terms",
                }
            )
        )
        if state != "draft":
            grant.action_submit()
            grant.action_approve()
        if state == "closed":
            grant.action_close()
        grants |= grant
    projects = env["project.project"].create(
        [
            {
                "name": "NGO11 Existing Ordinary Project",
                "date_start": "2026-01-01",
                "date": "2026-12-31",
            },
            {"name": "NGO11 Existing Archived Ordinary Project", "active": False},
        ]
    )
    active = grants.filtered(lambda g: g.state == "active")
    document = env["ir.attachment"].create(
        {
            "name": "NGO11 existing agreement.txt",
            "res_model": "ngo.grant",
            "res_id": active.id,
            "raw": b"NGO11 existing agreement bytes",
            "public": False,
        }
    )
    env["ir.config_parameter"].create(
        {
            "key": SEED_KEY,
            "value": json.dumps(
                {
                    "grants": snapshot(grants, GRANT_FIELDS),
                    "projects": snapshot(projects, PROJECT_FIELDS),
                    "document_id": document.id,
                    "document_checksum": document.checksum,
                    "grant_manager_id": manager.id,
                    "company_id": env.company.id,
                }
            ),
        }
    )
    env.cr.commit()
    print("NGO11_UPGRADE_SEED_OK: ordinary projects, grants and agreement document committed")


def verify(env):
    from odoo.exceptions import ValidationError
    from odoo.tests.common import new_test_user

    expected = load(env, SEED_KEY)
    grants = env["ngo.grant"].browse([row["id"] for row in expected["grants"]])
    projects = (
        env["project.project"]
        .with_context(active_test=False)
        .browse([row["id"] for row in expected["projects"]])
    )
    assert snapshot(grants, GRANT_FIELDS) == expected["grants"]
    assert snapshot(projects, PROJECT_FIELDS) == expected["projects"]
    assert all(not grant.company_id for grant in grants), "Historical ownership was guessed"
    assert all(not project.is_ngo_project and not project.ngo_code for project in projects)
    assert not env["ngo.project.grant.allocation"].search_count([]), "Installation invented funding"
    document = env["ir.attachment"].browse(expected["document_id"])
    assert document.checksum == expected["document_checksum"]
    assert document.res_id == grants.filtered(lambda g: g.state == "active").id
    with document.raw.open() as content:
        assert content.read() == b"NGO11 existing agreement bytes"
    company_id = expected["company_id"]
    manager = new_test_user(
        env,
        login="upgrade11_project_manager",
        groups="ngo_projects.group_ngo_project_manager",
        company_id=company_id,
        company_ids=[(6, 0, [company_id])],
    )
    approver = new_test_user(
        env,
        login="upgrade11_funding_approver",
        groups="ngo_projects.group_funding_approver",
        company_id=company_id,
        company_ids=[(6, 0, [company_id])],
    )
    project = (
        env["project.project"]
        .with_user(manager)
        .create(
            {
                "name": "NGO11 New Registry Project",
                "is_ngo_project": True,
                "ngo_code": "  UPGRADE-11  ",
                "company_id": company_id,
                "user_id": manager.id,
                "date_start": "2026-01-01",
                "date": "2026-12-31",
                "ngo_budget_amount": 1000,
            }
        )
    )
    grant = grants.filtered(lambda g: g.state == "active")
    values = {
        "grant_id": grant.id,
        "project_id": project.id,
        "amount": 100,
        "date_start": "2026-02-01",
        "date_end": "2026-11-30",
    }
    try:
        with env.cr.savepoint():
            env["ngo.project.grant.allocation"].with_user(manager).create(values)
    except ValidationError:
        pass
    else:
        raise AssertionError("Companyless historical grant was linked")
    grants.with_user(env["res.users"].browse(expected["grant_manager_id"])).write(
        {"company_id": company_id}
    )
    allocation = env["ngo.project.grant.allocation"].with_user(manager).create(values)
    allocation.with_user(approver).action_approve()
    project.action_archive()
    assert project.ngo_state == "draft" and project.ngo_funded_amount == 100
    assert grant.ngo_allocated_amount == 100
    assert allocation.state == "approved" and len(allocation.event_ids) == 1
    env["ir.config_parameter"].create(
        {
            "key": VERIFIED_KEY,
            "value": json.dumps(
                {
                    "project": snapshot(
                        project,
                        PROJECT_FIELDS
                        + ["is_ngo_project", "ngo_code", "ngo_state", "ngo_budget_amount"],
                    ),
                    "allocation": snapshot(allocation, ALLOCATION_FIELDS),
                    "events": snapshot(allocation.event_ids, EVENT_FIELDS),
                    "grants": snapshot(grants, GRANT_FIELDS + ["company_id"]),
                }
            ),
        }
    )
    env.cr.commit()
    print("NGO11_UPGRADE_VERIFY_OK: legacy ownership/data preserved; explicit association approved")


def verify_update(env):
    expected = load(env, VERIFIED_KEY)
    project = (
        env["project.project"].with_context(active_test=False).browse(expected["project"][0]["id"])
    )
    allocation = env["ngo.project.grant.allocation"].browse(expected["allocation"][0]["id"])
    grants = env["ngo.grant"].browse([row["id"] for row in expected["grants"]])
    assert (
        snapshot(
            project,
            PROJECT_FIELDS + ["is_ngo_project", "ngo_code", "ngo_state", "ngo_budget_amount"],
        )
        == expected["project"]
    )
    assert snapshot(allocation, ALLOCATION_FIELDS) == expected["allocation"]
    assert snapshot(allocation.event_ids, EVENT_FIELDS) == expected["events"]
    assert snapshot(grants, GRANT_FIELDS + ["company_id"]) == expected["grants"]
    assert project.ngo_funded_amount == 100 and allocation.grant_id.ngo_allocated_amount == 100
    env.cr.rollback()
    print("NGO11_UPDATE_CHECK_OK: archived project, allocation and approval history preserved")


def main(env, phase):
    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")
    phases = {"seed": seed, "verify": verify, "verify_update": verify_update}
    if phase not in phases:
        raise RuntimeError("Set NGO_PROJECT_UPGRADE_PHASE to seed, verify or verify_update")
    phases[phase](env)


if "env" in globals():
    main(globals()["env"], os.environ.get("NGO_PROJECT_UPGRADE_PHASE"))
elif __name__ == "__main__":
    raise SystemExit("Pipe to odoo shell with NGO_PROJECT_UPGRADE_PHASE set")
