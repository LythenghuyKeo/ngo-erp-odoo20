"""Seed/verify an NGO-09 → NGO-10 upgrade through disposable ``odoo shell``.

Seed with the baseline addon, upgrade ngo_grants, then verify with the new addon.
Only this disposable fixture harness commits; application methods never do.
"""

import json
import os

EXPECTED_KEY = "ngo10.upgrade_expected"
PRESERVED_FIELDS = [
    "name",
    "donor_id",
    "amount",
    "currency_id",
    "state",
    "agreement_reference",
    "start_date",
    "end_date",
    "funding_terms",
    "reporting_frequency",
]


def seed(env):
    if "legacy_approval" in env["ngo.grant"]._fields:
        raise RuntimeError("Seed with NGO-09 before installing the approval lifecycle")
    parameters = env["ir.config_parameter"]
    if parameters.search_count([("key", "=", EXPECTED_KEY)]):
        raise RuntimeError("Fixture already exists; use another disposable database")
    donor = env["res.partner"].create({"name": "NGO10 Upgrade Donor", "is_donor": True})
    grants = env["ngo.grant"]
    for state in ("draft", "active", "closed"):
        grant = env["ngo.grant"].create(
            {
                "name": f"NGO10 Legacy {state}",
                "donor_id": donor.id,
                "amount": 123.45,
                "state": state,
                "agreement_reference": "LEGACY-AWARD",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )
        # NGO-09 permits incomplete historic active/closed terms after activation.
        grant.write({"agreement_reference": False, "start_date": False, "end_date": False})
        grants |= grant
    active = grants.filtered(lambda g: g.state == "active")
    document = env["ir.attachment"].create(
        {
            "name": "Legacy agreement.txt",
            "res_model": "ngo.grant",
            "res_id": active.id,
            "raw": b"NGO10 legacy agreement bytes",
            "public": False,
        }
    )
    parameters.create(
        {
            "key": EXPECTED_KEY,
            "value": json.dumps(
                {
                    "grants": grants.read(PRESERVED_FIELDS),
                    "document_id": document.id,
                    "checksum": document.checksum,
                }
            ),
        }
    )
    env.cr.commit()
    print("NGO10_UPGRADE_SEED_OK: draft/active/closed rows and document committed")


def verify(env):
    from odoo.exceptions import AccessError, UserError, ValidationError
    from odoo.tests.common import new_test_user

    expected = json.loads(
        env["ir.config_parameter"].search([("key", "=", EXPECTED_KEY)], limit=1).value
    )
    manager = new_test_user(env, login="upgrade10_manager", groups="ngo_grants.group_grant_manager")
    approver = new_test_user(
        env, login="upgrade10_approver", groups="ngo_grants.group_grant_approver"
    )
    for before in expected["grants"]:
        grant = env["ngo.grant"].browse(before["id"]).with_user(manager)
        assert json.loads(json.dumps(grant.read(PRESERVED_FIELDS)[0])) == before
        assert grant.legacy_approval == (before["state"] in {"active", "closed"})
        assert not grant.approved_by and not grant.approved_on
        assert not grant.submitted_by and not grant.submitted_on
        assert not grant.returned_by and not grant.returned_on
        assert not grant.closed_by and not grant.closed_on
        grant.write({"funding_terms": "Legacy remains usable"})
        if grant.state == "active":
            grant.action_close()
            assert grant.state == "closed" and grant.closed_by == manager
            assert not grant.approved_by
        elif grant.state == "draft":
            try:
                with env.cr.savepoint():
                    grant.action_submit()
            except ValidationError:
                pass
            else:
                raise AssertionError("Incomplete legacy draft submitted")
            grant.write(
                {
                    "agreement_reference": "COMPLETED",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            )
            grant.action_submit()
            try:
                grant.action_approve()
            except AccessError:
                pass
            else:
                raise AssertionError("Manager approved without Approver role")
            grant.with_user(approver).action_approve()
            assert grant.approved_by == approver and not grant.legacy_approval
        try:
            grant.write({"state": "active"})
        except UserError:
            pass
        else:
            raise AssertionError("Direct state write bypassed workflow")
    document = env["ir.attachment"].browse(expected["document_id"])
    assert document.checksum == expected["checksum"]
    assert document.res_id in [row["id"] for row in expected["grants"] if row["state"] == "active"]
    with document.raw.open() as content:
        assert content.read() == b"NGO10 legacy agreement bytes"
    env.cr.rollback()
    print("NGO10_UPGRADE_CHECK_OK: data/document preserved, legacy and approval guards verified")


def main(env, phase):
    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")
    if phase not in {"seed", "verify"}:
        raise RuntimeError("Set NGO_APPROVAL_UPGRADE_PHASE to seed or verify")
    {"seed": seed, "verify": verify}[phase](env)


if "env" in globals():
    main(globals()["env"], os.environ.get("NGO_APPROVAL_UPGRADE_PHASE"))
elif __name__ == "__main__":
    raise SystemExit("Pipe to odoo shell with NGO_APPROVAL_UPGRADE_PHASE=seed or verify")
