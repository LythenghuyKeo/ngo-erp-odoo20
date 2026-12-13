"""Check NGO expense request races with independent disposable database transactions.

Pipe to Odoo shell after installing NGO Grants, NGO Projects, and NGO Expenses.
Fixtures are committed solely so separate worker cursors can see them.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


def main(env):
    from odoo import api
    from odoo.exceptions import AccessError, UserError, ValidationError
    from odoo.tests.common import new_test_user
    from psycopg2 import Error as DatabaseError

    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")

    token = uuid4().hex[:10]
    company_id = env.company.id

    requester = new_test_user(
        env, login=f"race14_requester_{token}", groups="ngo_expenses.group_expense_requester"
    )
    grant_manager = new_test_user(
        env,
        login=f"race14_grant_{token}",
        groups="ngo_grants.group_grant_approver,base.group_partner_manager",
    )
    approver = new_test_user(
        env, login=f"race14_approver_{token}", groups="ngo_projects.group_funding_approver"
    )
    manager = new_test_user(
        env, login=f"race14_manager_{token}", groups="ngo_projects.group_ngo_project_manager"
    )

    donor = env["res.partner"].create({"name": "NGO14 Race Donor", "is_donor": True})
    category = env["ngo.budget.category"].create(
        {
            "name": "NGO14 Race Category",
            "code": f"RACE_{token.upper()}",
            "description": "Disposable concurrency test category",
            "company_id": company_id,
        }
    )

    def grant(active=True):
        row = (
            env["ngo.grant"]
            .with_user(grant_manager)
            .create(
                {
                    "name": "NGO14 Race Award",
                    "company_id": company_id,
                    "donor_id": donor.id,
                    "amount": 1000,
                    "agreement_reference": f"NGO14-RACE-{token}",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            )
        )
        row.action_submit()
        row.action_approve()
        if not active:
            row.action_close()
        return row

    project_sequence = 0

    def project():
        nonlocal project_sequence
        project_sequence += 1
        return (
            env["project.project"]
            .with_user(manager)
            .create(
                {
                    "name": "NGO14 Race Project",
                    "is_ngo_project": True,
                    "ngo_code": f"RACE-{token}-{project_sequence}",
                    "user_id": manager.id,
                    "company_id": company_id,
                    "ngo_budget_amount": 500,
                    "date_start": "2026-01-01",
                    "date": "2026-12-31",
                }
            )
        )

    def allocation(award, proj):
        return (
            env["ngo.project.grant.allocation"]
            .with_user(manager)
            .create(
                {
                    "grant_id": award.id,
                    "project_id": proj.id,
                    "amount": 400,
                    "date_start": "2026-02-01",
                    "date_end": "2026-11-30",
                }
            )
        )

    registry = env.registry

    def request(operation, target, user_id, barrier=None):
        with registry.cursor() as cr:
            try:
                cr.execute("SET LOCAL lock_timeout = '15s'")
                cr.execute("SET LOCAL statement_timeout = '30s'")
                context = {"allowed_company_ids": [company_id]}
                worker_env = api.Environment(cr, user_id, context)

                if operation == "create_expense":
                    target_grant = worker_env["ngo.grant"].browse(target["grant_id"])
                    target_grant.read(["state", "company_id"])
                    if target["project_id"]:
                        worker_env["project.project"].browse(target["project_id"]).read(
                            ["company_id"]
                        )
                elif operation == "close_grant":
                    worker_env["ngo.grant"].browse(target).read(["state"])
                elif operation in {"cancel_allocation", "return_allocation"}:
                    worker_env["ngo.project.grant.allocation"].browse(target).read(["state"])
                elif operation == "change_currency":
                    worker_env["ngo.grant"].browse(target).read(["currency_id"])
                elif operation == "approve_expense":
                    worker_env["ngo.expense.request"].browse(target).read(["state"])
                else:
                    raise RuntimeError(f"Unknown race operation: {operation}")

                if barrier is not None:
                    barrier.wait(timeout=15)

                if operation == "create_expense":
                    worker_env["ngo.expense.request"].create(target)
                elif operation == "close_grant":
                    worker_env["ngo.grant"].browse(target).action_close()
                elif operation == "cancel_allocation":
                    worker_env["ngo.project.grant.allocation"].browse(target).action_cancel()
                elif operation == "return_allocation":
                    worker_env["ngo.project.grant.allocation"].browse(
                        target
                    ).action_return_to_draft()
                elif operation == "change_currency":
                    grant_row = worker_env["ngo.grant"].browse(target)
                    grant_row.write({"currency_id": alternate_currency_id})
                elif operation == "approve_expense":
                    worker_env["ngo.expense.request"].browse(target).action_approve()

                worker_env.flush_all()
                cr.commit()
                return "committed"
            except DatabaseError as exc:
                cr.rollback()
                if exc.pgcode == "40001":
                    return "serialization_retry"
                raise
            except (AccessError, UserError, ValidationError):
                cr.rollback()
                return "rejected"

    def race(operations, allow_expense_after_identity_change=False):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(request, operation, row_id, user_id, barrier)
                for operation, row_id, user_id in operations
            ]
            outcomes = [future.result(timeout=60) for future in futures]
        assert sorted(outcomes) == ["committed", "serialization_retry"], outcomes
        loser = outcomes.index("serialization_retry")
        # A new expense may use a changed currency once no old expense existed.
        expected_retry = (
            "committed"
            if allow_expense_after_identity_change and operations[loser][0] == "create_expense"
            else "rejected"
        )
        assert request(*operations[loser]) == expected_retry, (
            "Fresh request violated the current funding policy"
        )
        env.cr.rollback()
        env.invalidate_all()
        print(
            "NGO14_RACE_OK: "
            + "/".join(item[0] for item in operations)
            + f"; one commit, one serialization retry, fresh retry {expected_retry}"
        )

    env.flush_all()
    env.cr.commit()

    shared_grant = grant()
    env.flush_all()
    env.cr.commit()
    expense_target_grant_only = {
        "grant_id": shared_grant.id,
        "project_id": False,
        "category_id": category.id,
        "amount": 100,
        "expense_date": "2026-05-15",
        "description": "Test expense",
        "requester_id": requester.id,
    }
    race(
        [
            ("create_expense", expense_target_grant_only, requester.id),
            ("close_grant", shared_grant.id, grant_manager.id),
        ]
    )

    shared_grant_2 = grant()
    shared_project = project()
    shared_allocation = allocation(shared_grant_2, shared_project)
    shared_allocation.with_user(approver).action_approve()
    shared_allocation.with_user(approver).write({"decision_reason": "Concurrency test"})
    env.flush_all()
    env.cr.commit()

    expense_target_project = {
        "grant_id": shared_grant_2.id,
        "project_id": shared_project.id,
        "category_id": category.id,
        "amount": 100,
        "expense_date": "2026-05-15",
        "description": "Test expense with project",
        "requester_id": requester.id,
    }
    race(
        [
            ("create_expense", expense_target_project, requester.id),
            ("cancel_allocation", shared_allocation.id, approver.id),
        ]
    )

    shared_grant_3 = grant()
    shared_project_2 = project()
    shared_allocation_2 = allocation(shared_grant_3, shared_project_2)
    shared_allocation_2.with_user(approver).action_approve()
    shared_allocation_2.with_user(approver).write({"decision_reason": "Concurrency test"})
    env.flush_all()
    env.cr.commit()

    expense_target_project_2 = {
        "grant_id": shared_grant_3.id,
        "project_id": shared_project_2.id,
        "category_id": category.id,
        "amount": 100,
        "expense_date": "2026-05-15",
        "description": "Test expense for return",
        "requester_id": requester.id,
    }
    race(
        [
            ("create_expense", expense_target_project_2, requester.id),
            ("return_allocation", shared_allocation_2.id, approver.id),
        ]
    )

    legacy_grant = grant()
    # Reproduce historical approval without bypassing protected audit fields through RPC.
    env.flush_all()
    env.cr.execute("UPDATE ngo_grant SET legacy_approval = TRUE WHERE id = %s", (legacy_grant.id,))
    legacy_grant.invalidate_recordset()
    alternate_currency = env.ref("base.EUR")
    if alternate_currency == env.company.currency_id:
        alternate_currency = env.ref("base.USD")
    alternate_currency.active = True
    alternate_currency_id = alternate_currency.id
    env.flush_all()
    env.cr.commit()

    expense_target_legacy = {
        "grant_id": legacy_grant.id,
        "project_id": False,
        "category_id": category.id,
        "amount": 100,
        "expense_date": "2026-05-15",
        "description": "Test expense on legacy grant",
        "requester_id": requester.id,
    }
    race(
        [
            ("create_expense", expense_target_legacy, requester.id),
            ("change_currency", legacy_grant.id, grant_manager.id),
        ],
        allow_expense_after_identity_change=True,
    )
    expenses = env["ngo.expense.request"].search([("grant_id", "=", legacy_grant.id)])
    assert expenses and all(row.currency_id == legacy_grant.currency_id for row in expenses)

    reservation_grant = grant()
    reservation_project = project()
    reservation_allocation = allocation(reservation_grant, reservation_project)
    reservation_allocation.with_user(approver).action_approve()
    reservation_line = env["ngo.budget.line"].create(
        {
            "allocation_id": reservation_allocation.id,
            "category_id": category.id,
            "amount": 400,
        }
    )
    reservation_line.with_user(approver).action_approve()
    expense_manager = new_test_user(
        env,
        login=f"race25_manager_{token}",
        groups="ngo_expenses.group_expense_manager",
        company_id=company_id,
        company_ids=[(6, 0, [company_id])],
    )
    reservation_request_model = (
        env["ngo.expense.request"]
        .with_user(requester)
        .with_context(allowed_company_ids=[company_id])
    )
    reservation_requests = reservation_request_model.create(
        [
            {
                "grant_id": reservation_grant.id,
                "project_id": reservation_project.id,
                "category_id": category.id,
                "amount": 250,
                "expense_date": "2026-05-15",
                "description": f"Concurrent reservation {index}",
                "vendor_id": env["res.partner"]
                .create({"name": f"NGO25 Reservation Vendor {index}"})
                .id,
            }
            for index in (1, 2)
        ]
    )
    for expense in reservation_requests:
        expense.with_user(requester).action_submit()
        expense.with_user(expense_manager).action_approve()
    env.flush_all()
    env.cr.commit()

    race(
        [
            ("approve_expense", reservation_requests[0].id, grant_manager.id),
            ("approve_expense", reservation_requests[1].id, grant_manager.id),
        ]
    )
    env.invalidate_all()
    reservations = (
        env["ngo.funding.reservation"]
        .sudo()
        .search([("expense_request_id", "in", reservation_requests.ids)])
    )
    assert len(reservations) == 1, reservations.ids
    assert reservations.amount == 250, reservations.amount
    final_states = env["ngo.expense.request"].browse(reservation_requests.ids).mapped("state")
    assert sorted(final_states) == ["approved_pending_reservation", "pending_grant_approver"], (
        final_states
    )
    availability = (
        env["ngo.budget.availability"].sudo()._reservation_availability(reservation_line.sudo())
    )
    assert (
        reservation_line.currency_id.compare_amounts(availability[reservation_line.id], 150) == 0
    ), availability
    print("NGO25_RESERVATION_RACE_OK: one approval reserved; the overspend retry was rejected")

    print("NGO14_CONCURRENCY_OK: all concurrency races preserved invariants")


if "env" in globals():
    main(globals()["env"])
elif __name__ == "__main__":
    raise SystemExit("Pipe this script to odoo shell against a disposable ngo_test_* database")
