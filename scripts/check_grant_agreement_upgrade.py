"""Seed/verify a disposable NGO-09 upgrade database through ``odoo shell`` stdin.

Set NGO_UPGRADE_PHASE=seed with the old addon, then verify with the updated addon.
The harness owns its fixture transaction; production model methods never commit.
"""

import json
import os
from uuid import uuid4

EXPECTED_KEY = "ngo09.upgrade_expected"


def seed(env):
    if "agreement_reference" in env["ngo.grant"]._fields:
        raise RuntimeError("Seed with the baseline addon before upgrading")
    if env["ir.config_parameter"].search_count([("key", "=", EXPECTED_KEY)]):
        raise RuntimeError("Upgrade fixture already exists; use another disposable database")
    donor = env["res.partner"].create({"name": "NGO09 Upgrade Donor", "is_donor": True})
    rows = []
    for state in ("draft", "active", "closed"):
        grant = env["ngo.grant"].create(
            {
                "name": f"NGO09 Legacy {state}",
                "donor_id": donor.id,
                "amount": 123.45,
                "state": state,
            }
        )
        env["ir.model.data"].create(
            {
                "module": "ngo09_upgrade_fixture",
                "name": f"legacy_{state}",
                "model": "ngo.grant",
                "res_id": grant.id,
                "noupdate": True,
            }
        )
        rows.append(
            grant.read(
                ["name", "donor_id", "amount", "currency_id", "start_date", "end_date", "state"]
            )[0]
        )
    active = env.ref("ngo09_upgrade_fixture.legacy_active")
    documents = []
    for label, sharing in (
        ("private", {}),
        ("public", {"public": True}),
        ("token", {"access_token": uuid4().hex}),
    ):
        content = (
            b"NGO09 legacy agreement bytes"
            if label == "private"
            else f"Legacy {label} bytes".encode()
        )
        document = env["ir.attachment"].create(
            {
                "name": f"Legacy {label}.txt",
                "res_model": "ngo.grant",
                "res_id": active.id,
                "raw": content,
                **sharing,
            }
        )
        env["ir.model.data"].create(
            {
                "module": "ngo09_upgrade_fixture",
                "name": f"legacy_{label}_document",
                "model": "ir.attachment",
                "res_id": document.id,
                "noupdate": True,
            }
        )
        documents.append({"id": document.id, "checksum": document.checksum, "label": label})
    private, *shared = documents
    env["ir.config_parameter"].create(
        {
            "key": EXPECTED_KEY,
            "value": json.dumps(
                {
                    "grants": rows,
                    "document_id": private["id"],
                    "checksum": private["checksum"],
                    "donor_id": donor.id,
                    "legacy_shared": shared,
                }
            ),
        }
    )
    env.cr.commit()
    print("NGO09_UPGRADE_SEED_OK: legacy grants and private/public/token documents committed")


def verify(env):
    from odoo.exceptions import AccessError, ValidationError
    from odoo.tests.common import new_test_user

    expected = json.loads(
        env["ir.config_parameter"].search([("key", "=", EXPECTED_KEY)], limit=1).value
    )
    for before in expected["grants"]:
        grant = env["ngo.grant"].browse(before["id"])
        after = grant.read(
            ["name", "donor_id", "amount", "currency_id", "start_date", "end_date", "state"]
        )[0]
        assert json.loads(json.dumps(after)) == before
        assert not grant.agreement_reference and not grant.funding_terms
        assert not grant.reporting_frequency
    active = env.ref("ngo09_upgrade_fixture.legacy_active")
    assert active.donor_id.id == expected["donor_id"]
    manager = new_test_user(
        env,
        login="upgrade_agreement_manager",
        groups="base.group_user,ngo_grants.group_grant_manager",
    )
    viewer = new_test_user(
        env,
        login="upgrade_agreement_viewer",
        groups="base.group_user,ngo_grants.group_grant_viewer",
    )
    outsider = new_test_user(env, login="upgrade_agreement_no_role", groups="base.group_user")
    documents = [
        {"id": expected["document_id"], "checksum": expected["checksum"], "label": "private"},
        *expected["legacy_shared"],
    ]
    for info in documents:
        document = env["ir.attachment"].browse(info["id"])
        assert document.checksum == info["checksum"]
        assert (document.res_model, document.res_id) == ("ngo.grant", active.id)
        content = (
            b"NGO09 legacy agreement bytes"
            if info["label"] == "private"
            else f"Legacy {info['label']} bytes".encode()
        )
        with document.with_user(viewer).raw.open() as file:
            assert file.read() == content
        for token in (None, document.access_token):
            try:
                env["ir.binary"].with_user(outsider)._find_record(
                    res_model="ir.attachment", res_id=document.id, field="raw", access_token=token
                )
            except AccessError:
                pass
            else:
                raise AssertionError("Document download leaked to a no-role user")
        try:
            document.with_user(outsider).read(["name", "raw"])
        except AccessError:
            pass
        else:
            raise AssertionError("Document readable without a grant role")
        # Legacy sharing flags are retained, but access is private. Replacing a scan
        # must work without asking a manager to edit hidden storage/sharing metadata.
        document.with_user(manager).write({"raw": b"Replacement after upgrade"})
        with document.with_user(viewer).raw.open() as file:
            assert file.read() == b"Replacement after upgrade"
        assert (document.res_model, document.res_id) == ("ngo.grant", active.id)
    active.with_user(manager).write(
        {"name": active.name, "funding_terms": "Legacy remains editable"}
    )
    assert active.state == "active"
    draft = env.ref("ngo09_upgrade_fixture.legacy_draft").with_user(manager)
    try:
        with env.cr.savepoint():
            draft.action_activate()
    except ValidationError:
        pass
    else:
        raise AssertionError("Incomplete legacy draft activated")
    assert draft.state == "draft"
    env.cr.rollback()
    print(
        "NGO09_UPGRADE_CHECK_OK: legacy IDs, terms, states and document bytes/links preserved; role/download privacy verified"
    )


def main(env, phase):
    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")
    if phase not in {"seed", "verify"}:
        raise RuntimeError("Set NGO_UPGRADE_PHASE to seed or verify")
    {"seed": seed, "verify": verify}[phase](env)


if "env" in globals():
    main(globals()["env"], os.environ.get("NGO_UPGRADE_PHASE"))
elif __name__ == "__main__":
    raise SystemExit("Pipe this script to odoo shell with NGO_UPGRADE_PHASE=seed or verify")
