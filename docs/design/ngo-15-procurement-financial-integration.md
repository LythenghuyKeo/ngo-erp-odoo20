# NGO-15 — Procurement and Financial Integration Design

**Issue:** #20
**Epic:** EPIC-04
**Priority:** High
**Platform:** Odoo 20 Community / PostgreSQL
**Addon:** `ngo_procurement`
**Status:** Architecture proposal — pending finance decisions and implementation verification

---

## 1. Objective

Design a reliable integration between approved NGO expense requests, Odoo purchasing, vendor billing, and grant budget management.

The solution must provide:

1. Accurate budget commitments when purchase orders are approved.
2. Actual expenditure recognition when vendor bills or credit notes are posted.
3. Correct commitment release as expenditure is recognized.
4. Traceability from financial figures to source documents.
5. Protection against duplicate calculations, unauthorized access, race conditions, and data inconsistency.
6. Compatibility with standard Odoo 20 Community behavior.

### Non-goals

- Replacing Odoo's accounting engine.
- Implementing a custom general ledger.
- Building a generic event-sourcing framework.
- Reimplementing native purchase approval or payment workflows.
- Introducing an unnecessary repository or Unit of Work abstraction.
- Implementing historical as-of financial reporting unless separately approved.

## 2. Architecture and module ownership

| Module | Responsibility |
|---|---|
| `ngo_grants` | Grants, allocations, budgets, and funding policies |
| `ngo_expenses` | Expense requests and approval workflows |
| `purchase` | RFQs, purchase orders and vendor purchasing |
| `account` | Vendor bills, credit notes, journal entries and payments |
| `ngo_procurement` | Commitment projections, funding attribution, reconciliation and integration |

### Architecture decision A1 — Reuse Odoo ORM

Extend existing Odoo models with `_inherit`.

Do not duplicate `purchase.order`, `account.move`, or `account.move.line`.

Use ORM methods for business operations and narrowly scoped, parameterized PostgreSQL operations when necessary for locking.

### Architecture decision A2 — Single reconciliation service

One internal service owns commitment calculation and persistence.

Lifecycle adapters detect business transitions and delegate to the service.

No adapter independently increments or subtracts financial totals.

### Architecture decision A3 — Source of truth

- Odoo purchase records are authoritative for approved purchase obligations.
- Posted Odoo accounting records are authoritative for actual expenditure.
- The NGO commitment model is a derived current-state projection.
- Explicitly authorized releases are NGO business decisions and must be persisted.
- Projection repair must never modify source accounting documents.

## 3. Data model

### 3.1 `ngo.funding.commitment`

Represents the current funding obligation for one tracked PO line.

| Field | Type | Purpose |
|---|---|---|
| `purchase_line_id` | Many2one, unique | Source purchase line |
| `expense_request_id` | Many2one | Originating approved request |
| `grant_id` | Many2one | Funding grant |
| `allocation_id` | Many2one | Funding allocation |
| `budget_line_id` | Many2one | Budget category/line |
| `company_id` | Many2one | Owning company |
| `currency_id` | Many2one | Grant reporting currency |
| `committed_amount` | Monetary | Approved PO amount |
| `billed_amount` | Monetary | Net attributed posted bills |
| `released_amount` | Monetary | Authorized released obligation |
| `open_amount` | Monetary | Remaining obligation |
| `overbilled_amount` | Monetary | Excess billed over approved PO |
| `state` | Selection | `open`, `closed`, `cancelled` |

Constraints:

- Exactly one commitment per tracked PO line.
- Funding references must be valid for the same company.
- Monetary values must obey the approved rounding policy.
- A release must not exceed the releasable obligation.
- Business users cannot directly edit calculated balances.

Do not introduce a version field or a second financial event table without a demonstrated requirement.

### 3.2 `ngo.funding.bill.attribution`

Defines how an eligible accounting line affects a grant and, optionally, a PO commitment.

| Field | Purpose |
|---|---|
| `move_line_id` | Source `account.move.line` |
| `purchase_line_id` | Optional linked PO line |
| `expense_request_id` | Approved request |
| `allocation_id` | Funding allocation |
| `budget_line_id` | Budget line |
| `company_id` | Owning company |
| `attributed_amount` | Allocated source-currency amount |

The model supports both:

- PO-backed vendor bills.
- Direct vendor bills created from approved requests.

Attribution is independent of accounting posting state. Only eligible, posted accounting lines contribute to Actual.

If a standard PO or reversal relation is sufficient, reuse it rather than storing redundant references. Explicit attribution is required where a credit, split funding, or direct bill cannot be identified reliably from native relationships.

The combined attribution for an accounting line must not exceed the eligible accounting amount under the approved currency and tax policy.

### 3.3 Release records

Use a small dedicated release record when audit requirements require a reason, approver, amount, and timestamp.

A release must be attributable to its source commitment and must remain distinguishable from billing.

Do not represent a permanent release merely by changing a commitment's state.

## 4. Financial invariants

All budget reporting uses the grant reporting currency.

For each active commitment:

```text
C = committed_amount
B = net attributed posted bill amount
R = authorized released amount

open_amount = max(0, C - B - R)

overbilled_amount = max(0, B - C)
```

For each budget line:

```text
Actual = sum(eligible posted vendor bill attributions)
       - sum(eligible posted vendor credit attributions)

Open Commitments = sum(open_amount of active commitments)

Budget Exposure = Actual + Open Commitments

Available Budget = Approved Budget - Budget Exposure
```

### Required invariant rules

**I1 — No double counting**

A bill recognized as Actual reduces the open commitment through reconciliation, not through a second independent financial update.

**I2 — Idempotency**

Reprocessing the same source records produces the same projection and does not multiply financial effects.

**I3 — Attribution completeness**

Every eligible bill line is attributed exactly as required by the funding policy. Unattributed amounts must be rejected or reported, not silently omitted.

**I4 — Release stability**

An authorized release remains a distinct decision. Subsequent refunds or PO amendments must not silently recreate released obligations.

**I5 — Nonnegative open commitment**

Open commitment cannot become negative. Overbilling is reported independently.

**I6 — Posted accounting authority**

Draft and cancelled accounting entries do not contribute to Actual.

**I7 — Transactional consistency**

A failed accounting or purchasing transition cannot leave a successfully committed NGO financial update behind.

**I8 — Currency consistency**

Amounts in different currencies are converted before aggregation.

**I9 — Funding classification integrity**

Once monetary effects exist, changing grant, allocation, budget line or expense-request attribution requires an explicitly permitted correction workflow.

**I10 — Policy-based overspending**

Whether an operation that would exceed the available budget is rejected or allowed with an exception is governed by an approved business rule.

## 5. Commitment lifecycle

| Case | Event | Commitment effect | Actual effect |
|---|---|---|---|
| C1 | PO approved | Establish commitment | None |
| C2 | Partial bill posted | Reduce open balance | Increase |
| C3 | Final bill posted | Close fully billed obligation | Increase |
| C4 | Overbill posted | Floor open at zero, report excess | Increase full eligible amount |
| C5 | Bill legally reset or cancelled | Recompute affected commitment | Reduce |
| C6 | Attributed credit note posted | Recompute, respecting releases | Reduce |
| C7 | PO cancelled | Clear remaining obligation after core checks | No direct change |
| C8 | Confirmed PO amended | Recompute subject to validity rules | None |
| C9 | Remaining commitment released | Record authorized release and close eligible remainder | None |
| C10 | Payment/reconciliation | No change | No change |
| C11 | Expense request cancellation | Block while incompatible obligations exist | None |
| C12 | Grant/allocation closure | Block while incompatible obligations exist | None |
| C13 | Duplicate lifecycle execution | No duplicate effect | No duplicate effect |
| C14 | Direct bill posted | No PO commitment | Increase |
| C15 | Unattributed refund | Refuse attribution or flag for correction | No unsupported reduction |
| C16 | Failed transaction | Roll back all related changes | Roll back |
| C17 | Concurrent funding operations | Serialize and validate | Consistent totals |
| C18 | Future-dated bill deferred | No premature conversion | No effect until posted |
| C19 | Native accounting restriction | Preserve core refusal | No change |
| C20 | Historical exchange-rate correction | Require explicit correction policy | No silent retroactive change |

### PO states

A purchase order may require approval after confirmation.

Create the commitment only when the order actually reaches the effective confirmed purchase state. Include the subsequent `done` lifecycle where supported and preserve the obligation until legitimately billed, released or cancelled.

### Cancellation and amendments

Do not implement custom cancellation behavior that bypasses native Odoo restrictions.

For a confirmed PO, changes to financial amount, source request or funding classification require revalidation.

An amendment must not invalidate existing billed or released obligations without an explicit correction process.

## 6. Vendor billing and credit notes

### 6.1 Posting

The integration must account for the authoritative `_post()` pathway rather than relying exclusively on UI-facing `action_post()`.

Before an operation affecting NGO funding:

1. Identify affected grant and allocation records.
2. Authorize the action and validate company consistency.
3. Acquire funding locks in the defined order.
4. Revalidate funding conditions under the lock.
5. Execute the native Odoo operation.
6. Reconcile the source-backed financial projection.
7. Let Odoo complete or roll back the transaction.

Only genuinely posted entries affect Actual.

### 6.2 Reset, cancellation and corrections

Support legally permitted draft reset, cancellation, reversal and credit-note workflows.

Never assume a posted bill can always be reset.

When core accounting refuses a modification, NGO integration must preserve that refusal.

If an authorized operation removes a posted contribution, recalculation must remove the contribution once.

### 6.3 Credit notes

Use explicit attribution to the original financial obligation.

Required coverage:

- Full credit.
- Partial credit.
- Multiple credits.
- Credit without a PO relation.
- Credit after manual release.
- Incorrect cross-company attribution.
- Duplicate reconciliation.

Credits without reliable funding attribution must not silently affect unrelated commitments.

### 6.4 Payments

Payment status, reconciliation, and cash settlement have no effect on commitment or Actual under the current business policy.

They may be displayed as traceability information.

No budget-specific payment hooks are required for the MVP.

## 7. Transaction and concurrency design

### Transaction ownership

Odoo owns the database transaction.

Do not introduce an additional Unit of Work framework.

Do not call `cr.commit()` inside procurement hooks.

Do not swallow an exception that should cause the operation to roll back.

### Lock contract

Reuse `ngo.funding.policy._lock()` if its existing behavior and coverage are verified.

Lock all affected funding records in a deterministic order.

All operations that can create, modify or release commitments must obey the same locking policy as grant and allocation closure.

Validate the business condition after locks are held.

Avoid holding locks during unrelated long-running operations.

### Deadlock handling

- Acquire grants and allocations consistently.
- Avoid opposite lock ordering between PO and bill operations.
- Do not introduce unconditional retries around non-idempotent operations.
- Test concurrent transactions using separate database cursors.

### Atomicity

A successful source transition and its required funding projection update must belong to the same database transaction.

If the integration fails, the source transition must not be committed independently.

## 8. Security and company isolation

### Access policy

- Purchasers can create RFQs through approved request workflows.
- Expense managers can approve or manage requests according to existing rules.
- Accountants retain Odoo's accounting permissions.
- Grant viewers can read only authorized financial projections.
- Only designated managers can approve manual commitment releases.

### Server-side protection

All entry points must validate authorization.

UI button visibility is not a security boundary.

Ordinary users must not directly create, write or delete calculated commitment records.

Internal elevated writes must be narrowly scoped and justified.

### Company consistency

Request, grant, allocation, PO, vendor bill and commitment must belong to the same legal company under the NGO's policy.

Where standard Odoo allows cross-company relationships, the NGO-specific funding workflow must still enforce this restriction.

Use ACLs and record rules for access, with explicit ORM validations for integrity.

### Required security tests

- Unauthorized purchasing operation.
- Unauthorized manual release.
- Direct ORM balance manipulation.
- Cross-company PO linking.
- Cross-company bill attribution.
- Grant record access outside allowed companies.
- Elevated internal write with invalid funding references.

## 9. Currency and tax policy

### Currency conversion

- Commitments use the approved PO conversion date.
- Actuals use the bill accounting date.
- Credit notes use an approved conversion policy for reversals.
- Released amounts retain the appropriate historical monetary basis.

Use Odoo's currency conversion functionality and currency-specific rounding.

Store sufficient conversion metadata or stable converted values to prevent unintended historical changes when exchange-rate tables are modified.

### Taxes

The initial proposed basis is untaxed expenditure.

Finance must decide whether non-recoverable VAT, withholding, and other eligible costs form part of budget exposure.

Do not use untaxed commitment figures and tax-inclusive actual figures without an approved reconciliation rule.

## 10. OCA-oriented addon structure

```text
ngo_procurement/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   ├── purchase_order.py
│   ├── purchase_order_line.py
│   ├── account_move.py
│   ├── account_move_line.py
│   ├── funding_commitment.py
│   ├── funding_bill_attribution.py
│   ├── funding_release.py
│   └── funding_commitment_service.py
├── wizard/
│   ├── __init__.py
│   └── release_commitment.py
├── security/
│   ├── ir.model.access.csv
│   ├── procurement_groups.xml
│   └── procurement_rules.xml
├── views/
│   ├── purchase_order_views.xml
│   ├── funding_commitment_views.xml
│   └── procurement_menus.xml
├── tests/
│   ├── __init__.py
│   ├── common.py
│   ├── test_purchase_lifecycle.py
│   ├── test_bill_lifecycle.py
│   ├── test_credit_notes.py
│   ├── test_direct_bills.py
│   ├── test_commitment_invariants.py
│   ├── test_currency.py
│   ├── test_security.py
│   ├── test_concurrency.py
│   └── test_regression.py
└── README.md
```

Files should only be added for actual responsibilities; omit empty model extensions and premature abstractions.

### Implementation conventions

- Prefer short, descriptive Odoo ORM methods.
- Support multi-record operations.
- Use `@api.model_create_multi` for applicable create overrides.
- Do not use `ensure_one()` on legitimate batch operations.
- Never duplicate funding calculations across hooks.
- Avoid unnecessary `sudo()`.
- Avoid broad validation-bypass context flags.
- Use translated, actionable business errors.
- Use SQL constraints for stable uniqueness invariants.
- Keep business logic out of XML and UI-only onchange handlers.
- Use ORM `read_group` or batched queries where appropriate.
- Avoid N+1 accounting and commitment lookups.
- Preserve module dependency direction and avoid circular dependencies.

## 11. Regression and performance protection

### Existing behavior to preserve

- Standard RFQ creation.
- Direct PO confirmation and two-step approval.
- PO cancellation restrictions.
- Vendor bill creation and posting.
- Posted bill restrictions.
- Credit notes and reversals.
- Accounting lock-date restrictions.
- Payment registration and reconciliation.
- Unrelated journal entries.
- Multi-company accounting rules.
- Automatic posting, where supported.

### Performance tests

Measure query counts and execution time for representative batches of 1, 10, and 100 tracked PO/bill lines.

Include:

- Batch PO confirmation.
- Multiple bill lines attributed to one PO.
- Multiple PO lines on one bill.
- Grant closure with many commitments.
- Repeated reconciliation.

Reject significant query amplification unless measured and explicitly justified.

## 12. Verification strategy

### 12.1 Requirements and correctness — 5/5 gate

- Each business rule is mapped to an implementation location.
- C1–C20 have documented expected monetary outcomes.
- All finance policy decisions are approved.
- Source-of-truth and reporting definitions are unambiguous.
- Accounting and procurement lifecycle assumptions match the pinned Odoo build.

### 12.2 Regression protection — 5/5 gate

- All affected native callers are inspected.
- Two-step purchase approval is tested.
- Core accounting restrictions remain effective.
- Unrelated POs, bills, journal entries and payments are unaffected.
- Direct billing and existing NGO workflows remain supported.

### 12.3 Test effectiveness — 5/5 gate

- Tests cover success, failure, duplicate execution and batch operations.
- Exact financial totals are asserted, not only state changes.
- Credit-after-release and overbilling are tested.
- Concurrency tests use independent transactions.
- Failure injection verifies rollback.
- Tests are discovered and executed by CI.

### 12.4 Security and data integrity — 5/5 gate

- ACL and record-rule behavior is tested.
- Cross-company access and relationship integrity are tested.
- Unauthorized ORM mutation attempts are rejected.
- Lock ordering and atomicity are verified.
- Reconciliation is idempotent.
- Attributed accounting lines cannot be double-counted.

### 12.5 Maintainability — 5/5 gate

- OCA-style addon conventions are followed.
- No redundant accounting engine is introduced.
- The service is cohesive and adapters remain thin.
- Recalculation rules have one implementation.
- No avoidable circular dependencies.
- The final diff is understandable and appropriately scoped.

### 12.6 Verification evidence — 5/5 gate

- Exact Odoo source revision recorded.
- Environment and dependency versions recorded.
- Test commands and results recorded.
- Installation and upgrade tests performed.
- Security and concurrency results recorded.
- Query and performance measurements recorded.
- CI checks pass.
- Final reviewer approval documented.

## 13. Required test matrix

| Test | Scenario | Main assertion |
|---|---|---|
| T01 | PO confirmed | One commitment created |
| T02 | Two-step PO approval | No commitment before approval |
| T03 | Partial bill | Actual increases; open decreases |
| T04 | Final bill | Open reaches zero |
| T05 | Overbill | Full Actual recorded; excess reported |
| T06 | Credit note | Correct attributable Actual reduction |
| T07 | Credit after release | No unauthorized reopening |
| T08 | Bill reset | Correct reversal, no duplicate effect |
| T09 | PO cancelled | Native guards preserved |
| T10 | PO amendment | Invalid reductions rejected |
| T11 | Manual release | Role, reason and amount validated |
| T12 | Payment | No budget effect |
| T13 | Direct vendor bill | Actual counted without PO commitment |
| T14 | Repeated reconciliation | Same results |
| T15 | Cross-company link | Rejected |
| T16 | Unauthorized direct write | Rejected |
| T17 | Concurrent closure and PO confirm | No invalid final state |
| T18 | Failure after native transition | Entire transaction rolled back |
| T19 | Multi-currency invoice | Correct conversion and rounding |
| T20 | Unrelated accounting operation | Existing behavior preserved |
| T21 | Batch processing | No missing or duplicate commitments |
| T22 | Automatic posting | Recognized only after posting |
| T23 | Backfill repeated | No duplicate projections |
| T24 | Reporting reconciliation | Source and projection totals agree |

Each test must specify fixtures, execution, expected amounts, and failure behavior in implementation.

## 14. Reconciliation and operations

Implement a read-only consistency report comparing:

- Confirmed PO obligations.
- Posted accounting attributions.
- Persisted releases.
- Commitment projections.
- Budget exposure totals.

Identify orphaned commitments, duplicates, missing attributions, unexpected balances and company mismatches.

Repairs must be explicit, authorized, transactional and auditable.

### Upgrade/backfill

For existing records:

1. Identify eligible approved purchase orders.
2. Identify eligible posted bills and credits.
3. Establish reliable funding attribution.
4. Create missing commitment projections.
5. Reconcile calculated amounts.
6. Report unresolved inconsistencies.

Backfills must be idempotent and must not rewrite native accounting records.

## 15. Open business decisions

| Decision | Recommended default | Approval required |
|---|---|---|
| VAT | Untaxed commitment and Actual basis | Finance |
| Overbilling | Report exception, not silently truncate | Finance/PM |
| Release authority | Designated expense manager | PM |
| Multi-vendor split | Allow multiple PO lines per request with explicit attribution | PM |
| Unattributed credit | Block funding recognition until mapped | Finance |
| PO reduction below billed | Require controlled amendment; never silently erase overbilling | Finance |
| Historical reporting | Current-state reporting for MVP | PM/Finance |
| Conversion corrections | Explicit adjustment rather than silent recalculation | Finance |

These defaults are recommendations, not approved decisions.

## 16. Acceptance and delivery sequence

### Stage 1 — Design approval

- Confirm native Odoo lifecycle pathways.
- Approve business decisions.
- Approve source and model ownership.
- Verify dependencies against NGO-11, NGO-12, NGO-13 and NGO-14.
- Review architecture and test matrix.

### Stage 2 — Implementation

- Implement attribution and commitment models.
- Implement the shared reconciliation service.
- Add narrowly scoped Odoo adapters.
- Add security rules and the release workflow.
- Add reporting/reconciliation capabilities.

### Stage 3 — Verification

- Execute tests T01–T24.
- Validate rollback and concurrency.
- Run installation and migration tests.
- Measure performance.
- Run static checks.
- Review final diff and CI execution.

### Stage 4 — Release

- Confirm policy sign-off.
- Review residual risks.
- Reconcile representative accounting data.
- Document deployment/backfill and rollback strategy.
- Obtain reviewer approval.

## 17. Final design principle

**Odoo remains the source of truth for purchasing and accounting. NGO procurement adds funding-specific rules, traceable attribution and a deterministic commitment projection without duplicating Odoo's core accounting engine.**

A 5/5 score is earned through demonstrated correctness and verification, not through architecture complexity.