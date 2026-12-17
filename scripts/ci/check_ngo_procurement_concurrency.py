"""Check NGO procurement and commitment races with independent disposable database transactions.

Pipe to Odoo shell after installing every NGO addon. Fixtures are committed solely so separate
worker cursors can see them, so run this only against a disposable ngo_test_* database.

Each race starts two workers on their own cursors. Both read first (taking a snapshot), wait at
a barrier, then act. Whichever order PostgreSQL picks, the books must still reconcile: no money
counted twice, no orphan reservation, no commitment above its reservation.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

# Read-only sweeps. Fixed statements with no parameters, so there is nothing to inject into.
# Raw SQL is used on purpose: it checks the stored rows other cursors committed, not ORM caches.
ORPHAN_SWEEPS = {
    "live reservation on a request that is not approved": """
        SELECT r.id FROM ngo_funding_reservation r
        JOIN ngo_expense_request e ON e.id = r.expense_request_id
        WHERE r.state = 'reserved' AND e.state <> 'approved_pending_reservation'""",
    "released reservation still carried by an open commitment": """
        SELECT r.id FROM ngo_funding_reservation r
        JOIN ngo_funding_commitment c ON c.expense_request_id = r.expense_request_id
        WHERE r.state = 'released' AND c.open_amount > 0""",
    "reservation and confirmed order both block the same money": """
        SELECT r.id FROM ngo_funding_reservation r
        WHERE r.state = 'reserved' AND r.open_amount > 0 AND EXISTS (
            SELECT 1 FROM ngo_funding_commitment c
            JOIN purchase_order_line pl ON pl.id = c.purchase_line_id
            JOIN purchase_order po ON po.id = pl.order_id
            WHERE c.expense_request_id = r.expense_request_id
              AND po.state IN ('purchase', 'done'))""",
    "commitments exceed their reservation beyond per-line rounding": """
        SELECT c.expense_request_id FROM ngo_funding_commitment c
        JOIN ngo_funding_reservation r ON r.expense_request_id = c.expense_request_id
        GROUP BY c.expense_request_id, r.amount
        HAVING SUM(c.open_amount) > r.amount + 0.01 * COUNT(*)""",
    "expense request with more than one reservation": """
        SELECT expense_request_id FROM ngo_funding_reservation
        GROUP BY expense_request_id HAVING COUNT(*) > 1""",
}


def main(env):
    from odoo import api
    from odoo.exceptions import AccessError, UserError, ValidationError
    from odoo.tests.common import new_test_user
    from psycopg2 import Error as DatabaseError
    from psycopg2 import IntegrityError

    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")

    token = uuid4().hex[:10]
    company = env.company
    company_id = company.id
    currency = company.currency_id
    registry = env.registry
    company_ids = [(6, 0, [company_id])]

    def user(name, groups):
        return new_test_user(
            env,
            login=f"race28_{name}_{token}",
            groups=groups,
            company_id=company_id,
            company_ids=company_ids,
        )

    requester = user("requester", "ngo_expenses.group_expense_requester")
    expense_manager = user("expense_manager", "ngo_expenses.group_expense_manager")
    grant_approver = user("grant_approver", "ngo_grants.group_grant_approver")
    grant_manager = user(
        "grant_manager", "ngo_grants.group_grant_approver,base.group_partner_manager"
    )
    funding_approver = user(
        "funding_approver", "ngo_projects.group_funding_approver,account.group_account_invoice"
    )
    project_manager = user("project_manager", "ngo_projects.group_ngo_project_manager")
    purchase_user = user("purchase_user", "purchase.group_purchase_user")
    other_purchase_user = user("purchase_user_2", "purchase.group_purchase_user")

    donor = env["res.partner"].create({"name": "NGO28 Race Donor", "is_donor": True})
    vendor = env["res.partner"].create({"name": "NGO28 Race Vendor"})
    category = env["ngo.budget.category"].create(
        {
            "name": "NGO28 Race Category",
            "code": f"R28_{token.upper()}",
            "description": "Disposable procurement concurrency category",
            "company_id": company_id,
        }
    )
    product = env["product.product"].create({"name": f"NGO28 Product {token}", "purchase_ok": True})
    sequence = 0

    # ----------------------------------------------------------------- fixtures

    def funded_line(amount=400):
        """Create an approved grant, project, allocation and budget line, then commit them."""
        nonlocal sequence
        sequence += 1
        award = (
            env["ngo.grant"]
            .with_user(grant_manager)
            .create(
                {
                    "name": f"NGO28 Race Award {sequence}",
                    "company_id": company_id,
                    "donor_id": donor.id,
                    "amount": 1000,
                    "agreement_reference": f"NGO28-RACE-{token}-{sequence}",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            )
        )
        award.action_submit()
        award.action_approve()
        proj = (
            env["project.project"]
            .with_user(project_manager)
            .create(
                {
                    "name": f"NGO28 Race Project {sequence}",
                    "is_ngo_project": True,
                    "ngo_code": f"R28-{token}-{sequence}",
                    "user_id": project_manager.id,
                    "company_id": company_id,
                    "ngo_budget_amount": 500,
                    "date_start": "2026-01-01",
                    "date": "2026-12-31",
                }
            )
        )
        allocation = (
            env["ngo.project.grant.allocation"]
            .with_user(project_manager)
            .create(
                {
                    "grant_id": award.id,
                    "project_id": proj.id,
                    "amount": amount,
                    "date_start": "2026-02-01",
                    "date_end": "2026-11-30",
                }
            )
        )
        allocation.with_user(funding_approver).action_approve()
        line = env["ngo.budget.line"].create(
            {"allocation_id": allocation.id, "category_id": category.id, "amount": amount}
        )
        line.with_user(funding_approver).action_approve()
        return line

    def request_for(line, amount, approve=True):
        """Create an expense request for a budget line and approve it up to the final step."""
        expense = (
            env["ngo.expense.request"]
            .with_user(requester)
            .with_context(allowed_company_ids=[company_id])
            .create(
                {
                    "grant_id": line.grant_id.id,
                    "project_id": line.allocation_id.project_id.id,
                    "category_id": category.id,
                    "amount": amount,
                    "expense_date": "2026-05-15",
                    "description": f"NGO28 race expense {amount}",
                    "vendor_id": vendor.id,
                }
            )
        )
        expense.with_user(requester).action_submit()
        expense.with_user(expense_manager).action_approve()
        if approve:
            expense.with_user(grant_approver).action_approve()
        return expense

    def purchase_order(expense, prices, link=True):
        order = env["purchase.order"].create({"partner_id": vendor.id, "company_id": company_id})
        for price in prices:
            env["purchase.order.line"].create(
                {
                    "order_id": order.id,
                    "product_id": product.id,
                    "name": "NGO28 line",
                    "product_qty": 1,
                    "uom_id": env.ref("uom.product_uom_unit").id,
                    "price_unit": price,
                    "tax_ids": [(6, 0, [])],
                    "date_planned": "2026-11-25 09:00:00",
                }
            )
        if link:
            order.with_user(purchase_user).write({"ngo_expense_request_id": expense.id})
        return order

    def commit_fixtures():
        env.flush_all()
        env.cr.commit()
        env.invalidate_all()

    def reservation_of(expense):
        return (
            env["ngo.funding.reservation"].sudo().search([("expense_request_id", "=", expense.id)])
        )

    def commitments_of(order):
        return (
            env["ngo.funding.commitment"]
            .sudo()
            .search([("purchase_line_id", "in", order.order_line.ids)])
        )

    # ------------------------------------------------------------------- races

    def snapshot_then_act(worker_env, operation, target):
        """Return (snapshot, action): the read that opens the snapshot and the racing call."""
        if operation == "approve_expense":
            return (
                lambda: worker_env["ngo.expense.request"].browse(target).read(["state"]),
                lambda: worker_env["ngo.expense.request"].browse(target).action_approve(),
            )
        if operation == "release_reservation":
            return (
                lambda: worker_env["ngo.funding.reservation"].browse(target).read(["state"]),
                lambda: (
                    worker_env["ngo.funding.reservation"]
                    .browse(target)
                    .action_release("NGO28 race release")
                ),
            )
        if operation == "release_partial":
            reservation_id, amount, seen = target
            return (
                lambda: (
                    worker_env["ngo.funding.reservation"].browse(reservation_id).read(["state"])
                ),
                lambda: (
                    worker_env["ngo.funding.reservation"]
                    .browse(reservation_id)
                    .action_release("NGO30 race release", amount=amount, expected_open_amount=seen)
                ),
            )
        if operation == "link_order":
            order_id, request_id = target
            return (
                lambda: worker_env["purchase.order"].browse(order_id).read(["state"]),
                lambda: (
                    worker_env["purchase.order"]
                    .browse(order_id)
                    .write({"ngo_expense_request_id": request_id})
                ),
            )
        if operation == "confirm_order":
            return (
                lambda: worker_env["purchase.order"].browse(target).read(["state"]),
                lambda: worker_env["purchase.order"].browse(target).button_confirm(),
            )
        if operation == "cancel_order":
            return (
                lambda: worker_env["purchase.order"].browse(target).read(["state"]),
                lambda: worker_env["purchase.order"].browse(target).button_cancel(),
            )
        if operation == "release_commitment":
            return (
                lambda: worker_env["ngo.funding.commitment"].browse(target).read(["state"]),
                lambda: (
                    worker_env["ngo.funding.commitment"]
                    .browse(target)
                    .action_release(30, "NGO28 race release")
                ),
            )
        if operation == "attribute_bill":
            move_line_id, budget_line_id, commitment_id = target
            return (
                lambda: worker_env["account.move.line"].browse(move_line_id).read(["balance"]),
                lambda: worker_env["ngo.funding.bill.attribution"].action_attribute(
                    move_line_id, budget_line_id, commitment_id=commitment_id
                ),
            )
        raise RuntimeError(f"Unknown race operation: {operation}")

    def request(operation, target, user_id, barrier=None):
        with registry.cursor() as cr:
            try:
                cr.execute("SET LOCAL lock_timeout = '15s'")
                cr.execute("SET LOCAL statement_timeout = '30s'")
                worker_env = api.Environment(cr, user_id, {"allowed_company_ids": [company_id]})
                snapshot, act = snapshot_then_act(worker_env, operation, target)
                snapshot()
                if barrier is not None:
                    barrier.wait(timeout=15)
                act()
                worker_env.flush_all()
                cr.commit()
                return "committed"
            except IntegrityError as exc:
                cr.rollback()
                if exc.pgcode != "23505":  # only a UNIQUE backstop counts as a rejection
                    raise
                return "rejected"
            except DatabaseError as exc:
                cr.rollback()
                if exc.pgcode == "40001":
                    return "serialization_retry"
                raise
            except (AccessError, UserError, ValidationError):
                cr.rollback()
                return "rejected"

    def race(*operations):
        """Run two operations at once and return (outcomes, outcomes of a fresh retry)."""
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(request, *operation, barrier) for operation in operations]
            outcomes = [future.result(timeout=60) for future in futures]
        assert outcomes.count("committed") >= 1, f"No racer committed: {outcomes}"
        retries = [
            request(*operation) if outcome == "serialization_retry" else None
            for operation, outcome in zip(operations, outcomes, strict=True)
        ]
        # End the main cursor's snapshot so later reads see what the workers committed.
        env.cr.rollback()
        env.invalidate_all()
        return outcomes, retries

    # -------------------------------------------------------------- invariants

    def assert_books_reconcile(line):
        """Cross-check the aggregate availability against independent per-row sums."""
        env.invalidate_all()
        values = env["ngo.budget.availability"].sudo()._availability_for_lines(line.sudo())
        row = values["lines"][line.id]
        reservations = (
            env["ngo.funding.reservation"].sudo().search([("budget_line_id", "=", line.id)])
        )
        commitments = (
            env["ngo.funding.commitment"].sudo().search([("budget_line_id", "=", line.id)])
        )
        attributions = (
            env["ngo.funding.bill.attribution"].sudo().search([("budget_line_id", "=", line.id)])
        )
        expected_open = sum(reservations.mapped("open_amount")) + sum(
            commitments.mapped("open_amount")
        )
        expected_actual = sum(attributions.mapped("amount"))
        assert currency.compare_amounts(row["open"], expected_open) == 0, (row, expected_open)
        assert currency.compare_amounts(row["actual"], expected_actual) == 0, (
            row,
            expected_actual,
        )
        assert currency.compare_amounts(row["open"], 0) >= 0, row
        assert currency.compare_amounts(row["available"], 0) >= 0, f"Overspent: {row}"
        return row

    def assert_no_orphans():
        for label, query in ORPHAN_SWEEPS.items():
            env.cr.execute(query)
            rows = env.cr.fetchall()
            assert not rows, f"{label}: {rows}"
        env.cr.rollback()

    def done(name, outcomes, retries):
        print(f"NGO28_RACE_OK: {name}; outcomes={outcomes}; fresh retries={retries}")

    # ------------------------------------------------------------------ scenes

    # R1: linking an RFQ while the reservation is released. Both take the allocation lock.
    line = funded_line()
    expense = request_for(line, 250)
    order = purchase_order(expense, [250], link=False)
    commit_fixtures()
    reservation = reservation_of(expense)
    outcomes, retries = race(
        ("link_order", (order.id, expense.id), purchase_user.id),
        ("release_reservation", reservation.id, funding_approver.id),
    )
    reservation, order = reservation.sudo(), order.sudo()
    assert not (order.ngo_expense_request_id and reservation.state == "released"), (
        "An RFQ was linked to a released reservation",
        order.ngo_expense_request_id.id,
        reservation.state,
    )
    assert_books_reconcile(line)
    assert_no_orphans()
    done("link_order/release_reservation", outcomes, retries)

    # R2: two users confirm the same linked order at once.
    line = funded_line()
    expense = request_for(line, 250)
    order = purchase_order(expense, [100, 50])
    commit_fixtures()
    outcomes, retries = race(
        ("confirm_order", order.id, purchase_user.id),
        ("confirm_order", order.id, other_purchase_user.id),
    )
    assert order.sudo().state == "purchase", (order.state, outcomes, retries)
    assert len(commitments_of(order)) == 2, "Duplicate or missing commitments"
    row = assert_books_reconcile(line)
    assert currency.compare_amounts(row["open"], 150) == 0, row  # commitments, not 250 + 150
    assert_no_orphans()
    done("confirm_order/confirm_order", outcomes, retries)

    # R3: confirm and cancel at once. Exposure ends up on the order or the reservation, once.
    line = funded_line()
    expense = request_for(line, 250)
    order = purchase_order(expense, [100])
    commit_fixtures()
    outcomes, retries = race(
        ("confirm_order", order.id, purchase_user.id),
        ("cancel_order", order.id, purchase_user.id),
    )
    row = assert_books_reconcile(line)
    state = order.sudo().state
    expected_open = 100 if state in ("purchase", "done") else 250
    assert currency.compare_amounts(row["open"], expected_open) == 0, (state, row)
    assert_no_orphans()
    done("confirm_order/cancel_order", outcomes, retries)

    # R5: two approvers approve the same request. Exactly one reservation may exist.
    line = funded_line()
    expense = request_for(line, 250, approve=False)
    commit_fixtures()
    outcomes, retries = race(
        ("approve_expense", expense.id, grant_approver.id),
        ("approve_expense", expense.id, grant_manager.id),
    )
    assert len(reservation_of(expense)) == 1, "Duplicate approval created two reservations"
    row = assert_books_reconcile(line)
    assert currency.compare_amounts(row["open"], 250) == 0, row
    assert_no_orphans()
    done("approve_expense/approve_expense (same request)", outcomes, retries)

    # R6: approve a second request while the first request's order is confirmed.
    line = funded_line(400)
    first = request_for(line, 250)
    order = purchase_order(first, [100])
    second = request_for(line, 300, approve=False)
    commit_fixtures()
    outcomes, retries = race(
        ("confirm_order", order.id, purchase_user.id),
        ("approve_expense", second.id, grant_approver.id),
    )
    row = assert_books_reconcile(line)
    assert len(reservation_of(second)) <= 1
    assert currency.compare_amounts(row["open"] + row["actual"], 400) <= 0, f"Overspent: {row}"
    assert_no_orphans()
    done("confirm_order/approve_expense (shared line)", outcomes, retries)

    # R4: release part of a commitment while a bill is attributed to it.
    account = env["account.account"].search(
        [
            ("company_ids", "in", company_id),
            ("account_type", "in", ["expense", "expense_direct_cost", "expense_depreciation"]),
        ],
        limit=1,
    )
    if not account:
        raise RuntimeError("R4 needs an expense account; install a chart of accounts first")
    line = funded_line()
    expense = request_for(line, 250)
    order = purchase_order(expense, [50])
    order.with_user(purchase_user).button_confirm()
    bill = env["account.move"].create(
        {
            "move_type": "in_invoice",
            "partner_id": vendor.id,
            "company_id": company_id,
            "invoice_date": "2026-05-20",
            "invoice_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": "NGO28 bill",
                        "quantity": 1,
                        "price_unit": 30,
                        "account_id": account.id,
                        "tax_ids": [(6, 0, [])],
                    },
                )
            ],
        }
    )
    bill.action_post()
    commitment = commitments_of(order)
    commit_fixtures()
    outcomes, retries = race(
        ("release_commitment", commitment.id, funding_approver.id),
        (
            "attribute_bill",
            (bill.invoice_line_ids.id, line.id, commitment.id),
            funding_approver.id,
        ),
    )
    commitment = commitments_of(order)
    assert currency.compare_amounts(commitment.open_amount, 0) >= 0, commitment.open_amount
    assert_books_reconcile(line)
    assert_no_orphans()
    done("release_commitment/attribute_bill", outcomes, retries)

    # R7: the same partial release sent twice with the balance the approver saw.
    line = funded_line()
    expense = request_for(line, 250)
    commit_fixtures()
    reservation = reservation_of(expense)
    outcomes, retries = race(
        ("release_partial", (reservation.id, 100, 250), funding_approver.id),
        ("release_partial", (reservation.id, 100, 250), funding_approver.id),
    )
    reservation = reservation_of(expense)
    assert currency.compare_amounts(reservation.released_amount, 100) == 0, (
        "A double click freed money twice",
        reservation.released_amount,
    )
    assert len(reservation.release_ids) == 1, reservation.release_ids.mapped("amount")
    row = assert_books_reconcile(line)
    assert currency.compare_amounts(row["open"], 150) == 0, row
    assert_no_orphans()
    done("release_partial/release_partial (same balance)", outcomes, retries)

    env.cr.rollback()
    print("NGO28_CONCURRENCY_OK: all procurement races preserved the ledger invariants")


if "env" in globals():
    main(globals()["env"])
elif __name__ == "__main__":
    raise SystemExit("Pipe this script to odoo shell against a disposable ngo_test_* database")
