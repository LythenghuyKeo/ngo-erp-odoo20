# NGO-28: Budget Availability and Concurrency Integration Tests

## Status

Proposed on branch `test/ngo-28-financial-concurrency`; not merged. Adds tests and one CI step.
It builds on [NGO-25](ngo-25-atomic-grant-budget-reservation.md),
[NGO-26](ngo-26-po-confirmation-reservation.md) and
[NGO-27](ngo-27-po-commitment-tracking.md). No product behavior changes.

## What is tested

| Layer | File | Proves |
|---|---|---|
| Ledger scenarios | `addons/ngo_procurement/tests/test_financial_reconciliation.py` | Each event (reserve, link, confirm, bill, cancel, replace) moves `(open, actual, available)` once; a rejected confirmation leaves no commitment behind; direct calls that skip the UI are rejected |
| Real-database races | `scripts/ci/check_ngo_procurement_concurrency.py` | Two independent PostgreSQL transactions race, and the books still reconcile |

The races run in a disposable `ngo_test_*` database only, through `odoo shell`, like
`scripts/ci/check_ngo_expense_concurrency.py`. A normal `TransactionCase` cannot commit, so it
cannot prove a race. The script leaves committed rows, so run
it after the Odoo tests in the same database (as the CI step does), never before them.

## Races

Both workers read first (taking a snapshot), wait at a barrier, then act.

| Race | Invariant after both finish |
|---|---|
| Link RFQ and release the reservation | An RFQ is never linked to a released reservation |
| Confirm the same order twice (two users) | One commitment per line; money counted once |
| Confirm and cancel the same order | Exposure sits on the order or on the reservation, never both |
| Approve the same request twice | One reservation row |
| Confirm an order and approve a second request on one line | `open + actual` never exceeds the line |
| Release part of a commitment and attribute a bill to it | Open balance never negative |

A loser may report a serialization failure (`40001`) or a business rejection. Either is correct;
a double count is not.

## Reconciliation checks

After every race the script compares the aggregate availability with independent per-row sums,
requires `available >= 0`, and runs fixed read-only SQL sweeps for orphan or double-counted rows
(a live reservation on a request that is not approved, a released reservation still carried by an
open commitment, a reservation and a confirmed order blocking the same money, commitments above
their reservation beyond the documented per-line rounding, more than one reservation per request).

## Not covered

Sub-second timing is not asserted. A bill attributed after a partial release of the same
commitment is accepted by the existing rules and is not treated as a defect here.

## Upgrade and rollback

No schema change and no migration. Removing the CI step and the two test files reverts it.
