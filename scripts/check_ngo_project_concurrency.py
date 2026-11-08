"""Check NGO funding races with independent disposable database transactions.

Pipe to Odoo shell after installing NGO Grants + NGO Projects. Fixtures are
committed solely so separate worker cursors can see them. Never use a persistent
application database; no business-model method commits a transaction.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


def main(env):
    from odoo import api
    from odoo.exceptions import UserError, ValidationError
    from odoo.tests.common import new_test_user
    from psycopg2 import Error as DatabaseError

    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")
    token = uuid4().hex[:10]
    company_id = env.company.id
    manager = new_test_user(
        env, login=f"race11_manager_{token}", groups="ngo_projects.group_ngo_project_manager"
    )
    approver = new_test_user(
        env, login=f"race11_approver_{token}", groups="ngo_projects.group_funding_approver"
    )
    grant_manager = new_test_user(
        env, login=f"race11_grant_{token}", groups="ngo_grants.group_grant_approver"
    )
    donor = env["res.partner"].create({"name": "NGO11 Race Donor", "is_donor": True})

    def grant():
        row = (
            env["ngo.grant"]
            .with_user(grant_manager)
            .create(
                {
                    "name": "NGO11 Race Award",
                    "company_id": company_id,
                    "donor_id": donor.id,
                    "amount": 100,
                    "agreement_reference": "NGO11-RACE",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            )
        )
        row.action_submit()
        row.action_approve()
        return row

    sequence = 0

    def project():
        nonlocal sequence
        sequence += 1
        return (
            env["project.project"]
            .with_user(manager)
            .create(
                {
                    "name": "NGO11 Race Project",
                    "is_ngo_project": True,
                    "ngo_code": f"RACE-{token}-{sequence}",
                    "user_id": manager.id,
                    "company_id": company_id,
                    "ngo_budget_amount": 100,
                    "date_start": "2026-01-01",
                    "date": "2026-12-31",
                }
            )
        )

    def allocation(award, registry_project):
        return (
            env["ngo.project.grant.allocation"]
            .with_user(manager)
            .create(
                {
                    "grant_id": award.id,
                    "project_id": registry_project.id,
                    "amount": 80,
                    "date_start": "2026-02-01",
                    "date_end": "2026-11-30",
                }
            )
        )

    registry = env.registry

    def request(operation, allocation_id, user_id, barrier=None):
        with registry.cursor() as cr:
            try:
                cr.execute("SET LOCAL lock_timeout = '15s'")
                cr.execute("SET LOCAL statement_timeout = '30s'")
                worker_env = api.Environment(cr, user_id, {"allowed_company_ids": [company_id]})
                row = worker_env["ngo.project.grant.allocation"].browse(allocation_id)
                # Pin both repeatable-read snapshots before either request mutates a parent.
                row.read(["state", "amount"])
                row.grant_id.read(["amount", "state"])
                row.project_id.read(["ngo_budget_amount"])
                if barrier is not None:
                    barrier.wait(timeout=15)
                if operation == "approve":
                    row.action_approve()
                else:
                    row.project_id.write({"ngo_budget_amount": 50})
                worker_env.flush_all()
                cr.commit()
                return "committed"
            except DatabaseError as exc:
                cr.rollback()
                if exc.pgcode == "40001":
                    return "serialization_retry"
                raise
            except (UserError, ValidationError):
                cr.rollback()
                return "rejected"

    def race(operations):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(request, operation, row_id, user_id, barrier)
                for operation, row_id, user_id in operations
            ]
            outcomes = [future.result(timeout=60) for future in futures]
        assert sorted(outcomes) == ["committed", "serialization_retry"], outcomes
        loser = outcomes.index("serialization_retry")
        assert request(*operations[loser]) == "rejected", (
            "Fresh request bypassed capacity validation"
        )
        env.invalidate_all()

    shared_grant = grant()
    first = allocation(shared_grant, project())
    second = allocation(shared_grant, project())
    grant_case = [("approve", first.id, approver.id), ("approve", second.id, approver.id)]
    shared_project = project()
    third = allocation(grant(), shared_project)
    fourth = allocation(grant(), shared_project)
    project_case = [("approve", third.id, approver.id), ("approve", fourth.id, approver.id)]
    reduction_project = project()
    fifth = allocation(grant(), reduction_project)
    reduction_case = [("approve", fifth.id, approver.id), ("reduce", fifth.id, manager.id)]
    env.flush_all()
    env.cr.commit()

    race(grant_case)
    assert shared_grant.ngo_allocated_amount == 80
    assert (first | second).filtered(lambda row: row.state == "approved").mapped("amount") == [80]
    # Start the next main snapshot after previous verification reads.
    env.cr.rollback()
    race(project_case)
    assert shared_project.ngo_funded_amount == 80
    assert (third | fourth).filtered(lambda row: row.state == "approved").mapped("amount") == [80]
    env.cr.rollback()
    race(reduction_case)
    assert reduction_project.ngo_funded_amount <= reduction_project.ngo_budget_amount
    assert (fifth.state, reduction_project.ngo_budget_amount) in {
        ("approved", 100),
        ("draft", 50),
    }
    env.cr.rollback()
    print(
        "NGO11_CONCURRENCY_OK: shared-grant, shared-project and budget-reduction races preserved limits"
    )


if "env" in globals():
    main(globals()["env"])
elif __name__ == "__main__":
    raise SystemExit("Pipe this script to odoo shell against a disposable ngo_test_* database")
