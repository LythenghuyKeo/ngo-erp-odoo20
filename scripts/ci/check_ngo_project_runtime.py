"""Inspect the actual CI container's Odoo source and transaction assumptions."""

import hashlib
import inspect


def main(env):
    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Runtime inspection is restricted to disposable ngo_test_* databases")
    from odoo import models
    from odoo.addons.base.models import ir_access
    from odoo.addons.project.models import project_project

    expected = "5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517"
    for module in (project_project, ir_access):
        with open(inspect.getsourcefile(module), "rb") as source:
            digest = hashlib.sha256(source.read()).hexdigest()
        print(f"NGO11_SOURCE: {module.__name__} sha256={digest}")
        if module is project_project and digest != expected:
            raise AssertionError("Pinned Project source differs from the reviewed reference")
    assert hasattr(models, "Constraint")
    assert hasattr(env, "flush_all")
    assert hasattr(env["project.project"], "check_access")
    assert hasattr(env["res.currency"], "compare_amounts")
    assert "kind" in env["ir.access"]._fields
    for field in ("company_id", "currency_id", "date_start", "date", "account_id", "user_id"):
        assert field in env["project.project"]._fields
    assert env["project.project"]._fields["company_id"].compute == "_compute_company_id"
    # Read-only inspection establishes the isolation assumed by the lock/revision
    # protocol. The independent-cursor harness verifies its actual behavior.
    env.cr.execute("SHOW transaction_isolation")
    assert env.cr.fetchone()[0] == "repeatable read"
    print(
        "NGO11_RUNTIME_SOURCE_OK: reviewed Project source, access API, constraints and repeatable-read"
    )


if "env" in globals():
    main(globals()["env"])
elif __name__ == "__main__":
    raise SystemExit("Pipe this script into odoo shell on a disposable ngo_test_* database")
