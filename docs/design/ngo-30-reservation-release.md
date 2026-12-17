# NGO-30: Release Budget Reservations

**Issue:** [NGO-30 / #35](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/35)
**Addons:** `ngo_expenses`, `ngo_procurement` **Depends on:** [NGO-25](ngo-25-atomic-grant-budget-reservation.md), [NGO-26](ngo-26-po-confirmation-reservation.md)

## Scope

A Funding Approver can free all or part of what a reservation still blocks. Each release is a
retained row. Out of scope: automatic release when a purchase order is cancelled, and a requester
or Expense Manager cancelling an approved request. A rejection happens before approval, so it
never has a reservation to release.

## Decisions

| Topic | Decision |
|---|---|
| Who | Funding Approvers only, checked on the server. |
| Amount | `action_release(reason, amount=None, expected_open_amount=None)`. Omitting `amount` frees the whole open balance. |
| Partial | Less than the open balance: the reservation and the request stay active with a smaller balance. |
| Final | Equal to the open balance (or omitted): the reservation becomes `released` and the request `reservation_released`, as before. |
| Repeat | A release of a `released` reservation raises "Only active reservations can be released." and changes nothing. |
| Double click | `expected_open_amount` is the balance the approver saw. A different current balance is rejected ("Reload and try again"), so a retry cannot free money twice. |
| Purchase order cancel | Stays manual. A cancelled order makes the reservation block its unbilled amount again until an approver releases it. |

## Invariants

| Invariant | Enforced in |
|---|---|
| Release is within the open balance and positive (zero only to close) | `domain/reservation_rules.py` `plan_release`, `ngo.funding.reservation.release._check_release` |
| `released_amount` never exceeds the reserved amount | `ngo.funding.reservation._check_released_within_amount` |
| Only the unbilled, unreleased part is freed; billed money stays actual | `open_amount = amount - released - billed` (`ngo_procurement`) |
| Release, confirmation and approval do not race | `allocation._lock()` before the balance is read |
| A replacement order uses only `amount - released - billed` | `purchase.order._check_expense_confirmation` |
| History is never edited or deleted | `ngo.funding.reservation.release` `create`/`write`/`unlink` guards |

## Data contract

`ngo.funding.reservation.release` holds the reservation, amount, `balance_before`, `is_final`,
reason, actor and time. The reservation gains the stored `released_amount` (sum of its releases).
Funding Approvers read the history inside their allowed companies; nobody writes it directly.

## Upgrade, rollout and rollback

Adds one table and one stored column. Versions: `ngo_expenses` 20.0.1.5.0, `ngo_procurement`
20.0.1.6.0. The `ngo_procurement` post-migration gives every reservation released earlier one
final release row for the amount it freed (reserved amount less billed). Back up the database
and filestore together before upgrading a persistent database. Reverting the code leaves the
table and column in place; restore the backup for a full rollback.

## Not built here

There is no release screen yet. The release is a server method called by a Funding Approver; a
wizard for it is a follow-up.
