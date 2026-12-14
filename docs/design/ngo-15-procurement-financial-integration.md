# NGO-15: Procurement and Financial Integration

- Issue: #20 (EPIC-04), priority High
- Platform: Odoo 20 Community, PostgreSQL
- Addon: `ngo_procurement`
- Status: Partial implementation. NGO-23 provides approved expense-to-RFQ links; commitment
  posting, bill attribution, finance decisions (section 13) and the remaining implementation
  checks are still proposed or open.

## 1. Goal

Connect approved expense requests, Odoo purchasing, vendor bills and grant budgets so that:

1. Approving a purchase order (PO) commits budget.
2. Posting a vendor bill or credit note records actual spending.
3. Each posted bill reduces the open commitment once.
4. Every figure traces back to a source document.
5. The result is safe against double counting, unauthorized access and concurrent edits.

Out of scope: replacing Odoo accounting or building a ledger; event sourcing, repository or Unit of Work layers; reimplementing Odoo purchase approval or payments; historical "as of" reporting (needs separate approval).

NGO-23's implemented source-link boundary is documented in
[Approved Expense to Purchase Order Link](ngo-23-expense-procurement-link.md). It links an
approved expense to an existing, unconfirmed RFQ without creating a PO, purchase line, or funding
commitment.

## 2. Architecture

| Module | Owns |
|---|---|
| `ngo_grants` | Grants, allocations, budgets, funding policies |
| `ngo_expenses` | Expense requests and their approval |
| `purchase` | RFQs, POs, vendor purchasing |
| `account` | Bills, credit notes, journal entries, payments |
| `ngo_procurement` | Commitments, funding attribution, reconciliation |

Decisions:

- **A1. Reuse the Odoo ORM.** Extend models with `_inherit`. Do not copy `purchase.order`, `account.move` or `account.move.line`. Use SQL only for locking, and always parameterized.
- **A2. One service does the math.** A single internal service calculates and stores commitments. Hooks on PO and bill events only detect the change and call the service. No hook adds or subtracts totals itself. Reason: two places doing the math will drift.
- **A3. Source of truth.**
  - Odoo purchase records are the truth for approved obligations.
  - Posted Odoo accounting records are the truth for actual spending.
  - The commitment model is a derived, current-state copy.
  - Manual releases are NGO decisions and must be stored.
  - Repairing the copy never changes accounting documents.

## 3. Data model

### 3.1 `ngo.funding.commitment`

One record per tracked PO line.

| Field | Type | Purpose |
|---|---|---|
| `purchase_line_id` | Many2one, unique | Source PO line |
| `expense_request_id` | Many2one | Approved request |
| `grant_id`, `allocation_id`, `budget_line_id` | Many2one | Funding target |
| `company_id` | Many2one | Owning company |
| `currency_id` | Many2one | Grant reporting currency |
| `committed_amount` | Monetary | Approved PO amount |
| `billed_amount` | Monetary | Net posted bills attributed to this line |
| `released_amount` | Monetary | Authorized released amount |
| `open_amount` | Monetary | Remaining obligation |
| `overbilled_amount` | Monetary | Billed above the PO amount |
| `state` | Selection | `open`, `closed`, `cancelled` |

Rules:

- One commitment per PO line (SQL unique constraint).
- Funding references must belong to the same company.
- Amounts follow the approved rounding policy.
- A release cannot exceed what is still releasable.
- Users cannot edit calculated balances.
- No version field and no second event table until a real need appears.

### 3.2 `ngo.funding.bill.attribution`

Links an accounting line to a grant and, optionally, a PO commitment.

| Field | Purpose |
|---|---|
| `move_line_id` | Source `account.move.line` |
| `purchase_line_id` | Optional PO line |
| `expense_request_id` | Approved request |
| `allocation_id`, `budget_line_id` | Funding target |
| `company_id` | Owning company |
| `attributed_amount` | Amount in source currency |

- It covers PO-backed bills and direct bills made from approved requests.
- Only posted, eligible lines count toward Actual, whatever the attribution state.
- Reuse native PO or reversal links where they identify the line reliably. Use explicit attribution for credits, split funding and direct bills.
- Attributions on one accounting line cannot exceed its eligible amount under the currency and tax policy.

### 3.3 Release records

Keep a small release record with reason, approver, amount and date. It points to its commitment and stays separate from billing. Do not model a permanent release by only changing the commitment state.

## 4. Financial rules

All budget figures use the grant reporting currency.

```text
C = committed_amount
B = net posted bills attributed
R = authorized released amount

open_amount       = max(0, C - B - R)
overbilled_amount = max(0, B - C)

Actual            = posted bill attributions - posted credit attributions
Open Commitments  = sum of open_amount of active commitments
Budget Exposure   = Actual + Open Commitments
Available Budget  = Approved Budget - Budget Exposure
```

Invariants:

- **I1 No double counting.** A bill becomes Actual and reduces the commitment through one reconciliation, not two updates.
- **I2 Idempotent.** Reprocessing the same sources gives the same result.
- **I3 Complete attribution.** Every eligible bill line is attributed as policy requires. Unattributed amounts are rejected or reported, never dropped silently.
- **I4 Releases stay released.** Later refunds or PO changes do not silently reopen a released amount.
- **I5 Open is never negative.** Overbilling is reported separately.
- **I6 Posted only.** Draft and cancelled entries do not count as Actual.
- **I7 One transaction.** A failed accounting or purchase step cannot leave a committed NGO update behind.
- **I8 One currency.** Convert before adding.
- **I9 Stable classification.** After money has moved, changing grant, allocation, budget line or request needs an approved correction workflow.
- **I10 Overspending policy.** Whether going over budget is blocked or allowed as an exception is a business rule (section 13).

## 5. Commitment lifecycle

| Case | Event | Commitment | Actual |
|---|---|---|---|
| C1 | PO approved | Create | None |
| C2 | Partial bill posted | Open falls | Rises |
| C3 | Final bill posted | Close | Rises |
| C4 | Overbill posted | Open stays 0, excess reported | Rises by full eligible amount |
| C5 | Bill reset or cancelled | Recompute | Falls |
| C6 | Attributed credit note posted | Recompute, respecting releases | Falls |
| C7 | PO cancelled | Clear remaining obligation after native checks | None |
| C8 | Confirmed PO amended | Recompute under validity rules | None |
| C9 | Remainder released | Store release, close remainder | None |
| C10 | Payment or reconciliation | None | None |
| C11 | Request cancelled | Blocked while obligations exist | None |
| C12 | Grant or allocation closed | Blocked while obligations exist | None |
| C13 | Same event run twice | No second effect | No second effect |
| C14 | Direct bill posted | No commitment | Rises |
| C15 | Unattributed refund | Refuse or flag for correction | No unsupported drop |
| C16 | Transaction fails | Everything rolls back | Rolls back |
| C17 | Concurrent funding changes | Serialized and validated | Totals stay consistent |
| C18 | Future-dated bill | Not converted early | None until posted |
| C19 | Native accounting refuses | Keep the refusal | None |
| C20 | Exchange rate corrected later | Needs explicit correction policy | No silent change |

PO states:

- A PO may need approval after confirmation. Create the commitment only when the PO reaches its effective confirmed state.
- Include the later `done` state. Keep the obligation until it is billed, released or cancelled.

Cancellation and amendments:

- Never bypass Odoo's own cancellation limits.
- Changing a confirmed PO's amount, source request or funding needs revalidation.
- An amendment cannot invalidate billed or released amounts without an explicit correction process.

## 6. Bills, credit notes and payments

**Posting.** Hook the real `_post()` path, not only the UI `action_post()`. Before a bill post that affects funding: find the affected grants and allocations; check authorization and company; take locks in the fixed order; recheck funding under the lock; run the native operation; reconcile the commitment copy; let Odoo commit or roll back.

**Reset, cancel, correct.** Support only what Odoo allows and keep its refusals. Never assume a posted bill can be reset. If a permitted action removes a posted amount, remove it from Actual exactly once.

**Credit notes.** Credits point explicitly to the original obligation. A credit with no reliable funding link must not touch unrelated commitments. Cover: full, partial and multiple credits; credit without a PO; credit after a release; cross-company attribution; duplicate reconciliation.

**Payments.** Payment status, reconciliation and cash settlement do not change commitments or Actual. They may be shown for traceability. The MVP needs no payment hooks.

## 7. Transactions and locking

- Odoo owns the transaction: no Unit of Work layer, no `cr.commit()` in hooks, no swallowed exceptions that should roll back. A source change and its funding update commit together or not at all.
- Reuse `ngo.funding.policy._lock()` once its behavior and coverage are verified.
- Lock affected funding records in one fixed order, shared with grant and allocation closure and with both PO and bill operations. Validate after locking. Do not hold locks during slow unrelated work.
- No automatic retries of non-idempotent operations. Test concurrency with separate cursors.

## 8. Security and companies

- Purchase Users link existing unconfirmed RFQs to eligible approved expense requests under the
  NGO-23 contract. PO confirmation requires an active reservation that covers the order total
  ([NGO-26](ngo-26-po-confirmation-reservation.md)). Expense
  managers manage requests under existing rules. Accountants keep Odoo's accounting rights. Grant
  viewers read only projections they may see. Only designated managers approve manual releases.
- Every entry point checks authorization server-side; hidden buttons are not security.
- Ordinary users cannot create, write or delete calculated commitments. Elevated writes (`sudo()`) are narrow and justified.
- Request, grant, allocation, PO, bill and commitment share one legal company, even where standard Odoo allows otherwise. Use ACLs and record rules for access and ORM checks for integrity.

Security tests: unauthorized purchasing action, unauthorized release, direct ORM balance edit, cross-company PO link, cross-company bill attribution, grant access outside allowed companies, elevated write with invalid funding references.

## 9. Currency and tax

Currency:

- Commitments convert at the approved PO conversion date.
- Actuals convert at the bill accounting date.
- Credit notes follow an approved reversal conversion policy.
- Releases keep their original monetary basis.
- Use Odoo conversion and currency rounding. Store the conversion data or the converted values so later rate changes do not rewrite history.

Tax:

- Proposed basis is untaxed spending.
- Finance must decide whether non-recoverable VAT, withholding and other eligible costs count toward exposure.
- Never mix untaxed commitments with tax-inclusive actuals without an approved rule.

## 10. Addon structure and conventions

Add only files that have a real job. Planned: `models/` (PO and bill extensions, `funding_commitment.py`, `funding_bill_attribution.py`, `funding_release.py`, `funding_commitment_service.py`), `wizard/release_commitment.py`, `security/` (access CSV, groups, record rules), `views/` and `tests/`.

Follow `AGENTS.md` (Odoo 20 access CSV, `<list>` views, `@api.model_create_multi`). Also:

- Support batches; no `ensure_one()` on batch operations.
- Keep funding math in one place and logic out of XML and onchange handlers.
- Avoid unnecessary `sudo()` and broad bypass context flags.
- Raise translated, actionable errors; use SQL constraints for stable uniqueness.
- Use batched queries or `read_group`, not N+1 lookups. Keep dependencies one-directional.

## 11. Regression and performance

Preserve native behavior for RFQs, direct and two-step PO approval, PO cancellation limits, bill posting limits, credit notes, lock dates, payments, unrelated journal entries, multi-company rules and automatic posting.

Measure query count and time for batches of 1, 10 and 100 tracked lines: batch PO confirmation, many bill lines on one PO, many PO lines on one bill, grant closure with many commitments, repeated reconciliation. Reject large query growth unless measured and justified.

## 12. Tests

| Test | Scenario | Main check |
|---|---|---|
| T01 | PO confirmed | One commitment |
| T02 | Two-step PO approval | No commitment before approval |
| T03 | Partial bill | Actual up, open down |
| T04 | Final bill | Open is zero |
| T05 | Overbill | Full Actual, excess reported |
| T06 | Credit note | Correct Actual reduction |
| T07 | Credit after release | Release not reopened |
| T08 | Bill reset | Reversed once |
| T09 | PO cancelled | Native guards kept |
| T10 | PO amendment | Invalid reductions rejected |
| T11 | Manual release | Role, reason, amount checked |
| T12 | Payment | No budget effect |
| T13 | Direct vendor bill | Actual without commitment |
| T14 | Repeated reconciliation | Same result |
| T15 | Cross-company link | Rejected |
| T16 | Unauthorized direct write | Rejected |
| T17 | Concurrent closure and PO confirm | No invalid end state |
| T18 | Failure after native step | Full rollback |
| T19 | Multi-currency invoice | Correct conversion and rounding |
| T20 | Unrelated accounting action | Behavior unchanged |
| T21 | Batch processing | No missing or duplicate commitments |
| T22 | Automatic posting | Counted only after posting |
| T23 | Backfill repeated | No duplicates |
| T24 | Reporting reconciliation | Source and projection agree |

Planned files are `test_purchase_lifecycle.py`, `test_bill_lifecycle.py`, `test_credit_notes.py`, `test_direct_bills.py`, `test_commitment_invariants.py`, `test_currency.py`, `test_security.py`, `test_concurrency.py` and `test_regression.py`.

Each test must state its fixtures, steps, exact expected amounts and failure behavior. Assert exact totals, not only states. Tests must cover success, failure, duplicate runs and batches. Concurrency tests use independent transactions. Failure injection proves rollback. CI must discover and run all of them.

## 13. Open decisions

These are recommendations, not approved decisions.

| Decision | Recommended default | Approver |
|---|---|---|
| VAT | Untaxed basis for commitments and Actual | Finance |
| Overbilling | Report as an exception, do not truncate | Finance, PM |
| Release authority | Designated expense manager | PM |
| Multi-vendor split | Several PO lines per request with explicit attribution | PM |
| Unattributed credit | Block funding recognition until mapped | Finance |
| PO cut below billed amount | Controlled amendment; never erase overbilling | Finance |
| Historical reporting | Current state only for the MVP | PM, Finance |
| Exchange-rate corrections | Explicit adjustment, no silent recalculation | Finance |

## 14. Reconciliation and backfill

Build a read-only consistency report comparing confirmed PO obligations, posted attributions, stored releases, commitments and budget exposure. It lists orphaned or duplicate commitments, missing attributions, unexpected balances and company mismatches.

Repairs must be explicit, authorized, transactional and auditable.

Backfill for existing data: find eligible approved POs, posted bills and credits; establish funding attribution; create missing commitments; reconcile amounts; report what cannot be resolved. It is idempotent and never rewrites accounting records.

## 15. Delivery and acceptance

1. **Design approval.** Confirm native Odoo lifecycle paths, approve the section 13 decisions and model ownership, check dependencies on NGO-11 to NGO-14.
2. **Implementation.** Models, shared service, thin hooks, security rules, release workflow, reconciliation report.
3. **Verification.** Run T01 to T24, plus rollback, concurrency, install, upgrade, performance and static checks. Record the exact Odoo revision, versions, commands and results.
4. **Release.** Finance sign-off, residual risks reviewed, representative data reconciled, deployment, backfill and rollback documented, reviewer approval.

Acceptance:

- Every rule maps to one implementation location, and C1 to C20 have documented expected amounts.
- Lifecycle assumptions match the pinned Odoo build, and native restrictions still work.
- Security, cross-company, rollback, lock-order and idempotency tests pass, and no line is counted twice.
- No second accounting engine exists and hooks stay thin.

## 16. Principle

Odoo stays the source of truth for purchasing and accounting. `ngo_procurement` adds funding rules, traceable attribution and a predictable commitment copy, and nothing more.
