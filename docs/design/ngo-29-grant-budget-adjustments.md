# NGO-29: Grant Budget Adjustments

**Issue:** [NGO-29 / #34](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/34)
**Addon:** `ngo_projects` **Models:** `ngo.budget.adjustment`, `ngo.budget.adjustment.line`

## Scope

An approved budget line can be increased, decreased, or have money moved to another line of the
same allocation. Every change is a requested, approved and retained record. Out of scope: changing
the allocation amount, moving money across allocations or projects, and grant agreement amendments
([NGO-33](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/38)).

## Decisions

| Topic | Decision |
|---|---|
| Effective date | Required and stored for audit. It must fall inside the allocation period, and the change applies immediately on approval. |
| Approval | The assigned NGO Project Manager or a Funding Approver requests. A *different* Funding Approver approves or rejects. |
| Reallocation | An increase or decrease changes one line. A transfer changes two or more lines of one allocation and must net to zero. |
| History | `ngo.budget.line.amount` stays the current amount. `original_amount` is the amount at line approval. Each approved row keeps `amount_before` and `amount_after`. |

## Data contract

`ngo.budget.adjustment` holds the allocation, kind, reason, effective date, state (`draft`,
`approved`, `rejected`), requester, decider, decision time and decision reason. Its rows
(`ngo.budget.adjustment.line`) hold the budget line and a signed `delta`. The server fills
`amount_before` and `amount_after` when the adjustment is approved. Company, grant, project and
currency come from the allocation.

## Invariants and where they are enforced

| Invariant | Enforced in |
|---|---|
| Row shape matches the kind, and a transfer nets to zero | `domain/adjustment_rules.py`, called from `_check_request` |
| Only approved lines of an approved allocation are adjusted | `_check_request` |
| A line is never reduced below its actual plus open exposure | `action_approve`, after the allocation lock, using `ngo.budget.availability` |
| Lines never add up to more than the allocation amount | `ngo.budget.line._check_allocation_ceiling` after the amounts change |
| The requester cannot approve their own request, and an approver cannot edit another user's pending request | `action_approve`, `_check_content_editor` |
| Decided records are immutable and never deleted | `write`, `unlink` and row guards |
| A client cannot edit an approved line amount | `ngo.budget.line.write` is unchanged. The workflow uses the private `_apply_adjusted_amount`. |

Approval takes the same allocation lock as budget lines and reservations, so a decrease cannot pass
the exposure check while a reservation or order commitment is being created. A pending request
reserves nothing: it is checked again at approval. Draft requests are rejected, never deleted.

## Security

Requesting needs the assigned Project Manager or the Funding Approver role. Deciding needs the
Funding Approver role and a different user than the requester. Both are checked on the server.
Records follow the allowed companies and the parent allocation. Nobody can delete adjustments.

## Upgrade, rollout and rollback

The addon version is bumped to `20.0.1.4.0`. The upgrade adds two tables and the nullable
`original_amount` column, and a post-migration sets `original_amount = amount` for existing
approved and closed lines, which have never been adjusted. Draft lines get it when first approved.
Roll back with the matching database and filestore backup. Reverting the code leaves the new
tables and column in place.

## Tests

Pure rules are unit tested. `TransactionCase` tests with non-admin users cover increase, decrease,
transfer, chained history, ceiling and exposure boundaries, self-approval, unauthorized and
cross-company callers, direct writes, immutability and rejection.
