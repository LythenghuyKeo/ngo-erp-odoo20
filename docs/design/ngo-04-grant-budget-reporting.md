# NGO-04: Grant budget and donor reporting requirements

**Status:** Proposed — requirements and design only; awaiting review.
**Date:** 2026-11-04
**Issue:** [NGO-04 / #4](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/4)
**Baseline:** `main` at `0e80a35db9e924cc6bbf300c407bc715ace0f50f`.
**Builds on:** the NGO-03 project–grant allocation design in
[PR #6](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/6), which merged.
The proposed implementation [PR #7](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/7)
closed without merging. The [NGO-07 data contract](ngo-07-grant-project-contract.md)
consolidates that relationship and its current approval gates. Everything here
that depends on `ngo.project.grant.allocation` remains a plan, not existing code.
**Decision records:** refines ADR-002 (Accounting/Purchase reuse) and ADR-004 (budget
enforcement and concurrent approvals) deferred in
[architecture.md](../architecture.md#10-deferred-architecture-decisions-record-as-adrs).

## 1. Scope and requester decisions

This document defines how the NGO ERP will track allocated budgets, outstanding commitments,
actual expenditure and remaining funding, and specifies the Budget vs Actual report and its
Excel export. It changes no code. Financial posting, budget reservation and Excel generation
are future implementation issues (section 13).

Decisions confirmed by the requester on 2026-11-04 before drafting:

| Topic | Decision |
|---|---|
| Budget level | Budget lines per **project–grant allocation × expense category**; availability is checked per line |
| Actuals and receipts | From **Odoo Community Accounting**: posted vendor bills / journal items, and posted inbound donor payments |
| Currency | Source documents may be in another currency; convert into the grant currency **at the transaction date** |
| Sample | Markdown tables plus [ngo-04-budget-vs-actual-sample.csv](ngo-04-budget-vs-actual-sample.csv) |

## 2. Investigation evidence

### Repository baseline

[grant.py](../../addons/ngo_grants/models/grant.py) defines `ngo.grant` with `name`, `donor_id`
(`res.partner`), `amount` (`Monetary`), `currency_id` (defaults to the company currency),
`start_date`, `end_date` and `state` (`draft → active → closed`). The addon depends only on
`base`. There is no grant code, company field, project link, budget line, commitment, expense
or accounting link. `amount` is the award ceiling; nothing records funds received or spent.

### Pinned Odoo 20 Community image

Inspected a throwaway container from `odoo:20.0-20261015`
(`sha256:d5e3a26baa044867c826dddc09058f10e2582706bf83c146ea04fea889720c76`, the `FROM` line of
the `Dockerfile`). No running stack or database was touched.

| Finding | Consequence for this design |
|---|---|
| `account`, `analytic`, `purchase`, `purchase_requisition`, `hr_expense`, `project_account`, `project_purchase` are present | Commitments and actuals can come from standard Purchase and Accounting |
| No `account_budget` or other budget addon | Budget lines must be an NGO model; standard budgets are not available in this edition |
| `purchase.order.state`: `draft`, `sent`, `to approve`, `purchase`, `cancel`; `date_approve` set on confirmation | `purchase` is the commitment trigger; `date_approve` is the commitment conversion date |
| `purchase.order.line` stores `price_subtotal`, `qty_invoiced`, `qty_received`, `analytic_distribution` | Open commitment can be derived from ordered vs billed quantity |
| `account.move.state`: `draft`, `posted`, `cancel`; `move_type`, `invoice_date`, `date`, `payment_state` | Only posted moves count as actuals |
| `account.move.line`: `parent_state` (stored), `balance`, `amount_currency`, `currency_id`, `analytic_distribution` (JSON) | Actual amounts and the document currency are available per journal item |
| Journal items convert with `invoice_date or date` (`account_move_line.py`) | The actual's conversion date must match the date Odoo used for `balance` |
| `account.payment`: `payment_type` (`inbound`/`outbound`), `partner_type`, `state` (`draft`, `paid`, `reconciled`, `canceled`, `rejected`), `date`, `amount` | Donor receipts are inbound customer-side payments; no grant link exists |
| `res.currency._get_rates()` takes the latest rate before the date, else the earliest later rate, else **1.0** | Odoo never fails for a missing rate; NGO conversion must require an explicit rate |
| `res.currency._convert()`, `round()`, `compare_amounts()`, `is_zero()`; rates live on the root company | Reuse these helpers; never hand-roll rounding |
| `sql_db.py` opens cursors in `REPEATABLE READ`; `http/retrying.py` (`retrying()`, used by `service/model.py`) retries a request up to 5 times after serialization errors, then shows a concurrency error | Concurrency control must work with snapshots and whole-request retries (section 8) |

## 3. Financial concepts kept distinct

Each concept has one source and one effect on availability. They must never be netted
against each other or relabelled.

| Concept | Meaning | Source (proposed) | Recognised when | Effect on available budget |
|---|---|---|---|---|
| Award ceiling | Total the donor agreed to fund | `ngo.grant.amount` | Grant activated | None directly; caps allocations |
| Allocated budget | Part of an approved allocation assigned to an expense category | `ngo.budget.line.amount` (new) | Budget line approved | Sets the line's capacity |
| Commitment | Obligation to pay a vendor for goods/services not yet billed | Confirmed purchase order lines linked to a budget line | PO confirmed (`state = purchase`) | Reduces availability until billed or cancelled |
| Actual expenditure | Recognised cost charged to the grant | Posted journal items linked to a budget line on expense accounts | Bill / entry posted | Reduces availability permanently (refunds and reversals offset) |
| Payment | Cash paid to a vendor | Outbound `account.payment` reconciled with bills | Payment `state` is `paid` or `reconciled` | **None** — the cost was already counted when billed |
| Donor receipt | Cash received from the donor for the grant | Inbound `account.payment` linked to the grant | Payment `state` is `paid` or `reconciled` | **None** in the MVP — shown as funding received (decision D6) |

## 4. Proposed data model

All of this is a proposal for later addons (expected owners: `ngo_expenses` / `ngo_procurement`
for enforcement, `ngo_reporting` for the report). Field names are provisional.

### `ngo.budget.category` (new)

| Field | Type | Rule |
|---|---|---|
| `code` | Char | Required, uppercase, unique per company (for example `EQP`) |
| `name` | Char | Required |
| `company_id` | Many2one `res.company` | Required |
| `account_ids` | Many2many `account.account` | Expense accounts allowed for this category; posting to another account is rejected (decision D2) |
| `active` | Boolean | Archive instead of delete once used |

### `ngo.budget.line` (new)

| Field | Type | Rule |
|---|---|---|
| `allocation_id` | Many2one `ngo.project.grant.allocation`, `ondelete='restrict'` | Required; defines project, grant, company and currency |
| `category_id` | Many2one `ngo.budget.category` | Required; unique per allocation |
| `grant_id`, `project_id`, `company_id`, `currency_id` | Stored related, read-only | `currency_id` is the grant currency |
| `amount` | Monetary in `currency_id` | Required, finite, ≥ 0; sum of approved lines ≤ allocation `amount` |
| `state` | Selection `draft`, `approved`, `closed` | Server-managed transitions only |
| `committed_amount`, `actual_amount`, `available_amount` | Computed Monetary, not stored | Section 6; read access restricted like the line |
| `consumption_seq` | Integer, not shown in views | Incremented by every consuming transaction (section 8); the allocation, grant and project need an equivalent field |

### Links on standard models (`_inherit`)

| Model | New field | Rule |
|---|---|---|
| `purchase.order.line` | `ngo_budget_line_id` | Required on NGO-funded lines before confirmation; same company; account allowed by category; quantity must be positive |
| `purchase.order.line` | `ngo_committed_amount` (Monetary, grant currency), `ngo_commitment_date` | Written once at confirmation from the untaxed subtotal converted at `date_approve` |
| `account.move.line` | `ngo_budget_line_id` | Required on expense lines of NGO-funded bills/entries; one budget line per journal item (split lines to co-fund) |
| `account.move.line` | `ngo_amount` (Monetary, grant currency), `ngo_rate_date` | Written at posting, never recomputed from later rate edits |
| `account.payment` | `ngo_grant_id` | Optional; on inbound donor payments only; partner must be the grant donor (decision D7) |
| `ngo.grant` | `code` | Required, unique per company, used as the grant reference (decision D9) |

Project analytic distributions remain as Odoo computes them, so standard project profitability
keeps working; the explicit `ngo_budget_line_id` is what identifies the grant and category.
A consistency check requires the project's analytic account in the line's distribution.

## 5. Currency rules

1. Every budget line, commitment and actual in the report is expressed in the **grant
   currency**. Amounts in different grant currencies are never summed; totals are per currency.
2. If the source document currency equals the grant currency, use the document amount
   (`price_subtotal`, `amount_currency`) exactly — no round trip through the company currency.
3. Otherwise convert with `res.currency._convert()` from the **document currency** to the grant
   currency for the grant's company:
   - commitment: date of `purchase.order.date_approve` (company timezone);
   - actual: the date Odoo itself used for the journal item, `invoice_date` for bills and
     refunds, otherwise the accounting `date`;
   - donor receipt: `account.payment.date`.
4. If the grant currency equals the company currency and the document is foreign, the posted
   `balance` is already converted at that date; use it rather than converting a second time.
5. **Reject** the operation when the currencies differ and no `res.currency.rate` exists for
   the source currency on or before the conversion date. Odoo's silent fallback to the
   earliest later rate or to 1.0 is not acceptable for donor funds.
6. Round each converted line once with the grant currency (`currency.round()`), store it, and
   build every total as the sum of stored rounded amounts so report rows reconcile to details.
   Compare with `compare_amounts()`, never with float equality.
7. Later edits to exchange rates do not change stored commitments or actuals.
8. Realised FX gains/losses on paying a bill are treasury results, not grant expenditure, and
   are excluded unless the donor agreement says otherwise (decision D4).
9. NGO-03 restricts allocations to grants in the company currency for the MVP. This design
   works under that restriction (rule 4) and also defines rules 2–3 so the restriction can be
   lifted later without changing the report (decision D13).

## 6. Budget availability rules

For each approved budget line `L`, all amounts in the grant currency:

```text
open_commitment(L)  = Σ over confirmed PO lines linked to L of
                        ngo_committed_amount × max(0, product_qty − qty_invoiced) / product_qty
                        (NGO-funded lines with product_qty = 0 are rejected at confirmation)
actual(L, to D)     = Σ ngo_amount of posted journal items linked to L with accounting date ≤ D
                        (debits positive; refunds and reversals negative)
available(L)        = L.amount − open_commitment(L) − actual(L, today)
```

Rules:

- A commitment is released at the amount it reserved, proportionally to the billed quantity;
  it is never re-converted. The bill's own converted amount becomes the actual.
- A cancelled PO, or a PO line cancelled before billing, releases its open commitment.
- Draft or cancelled moves never count. Vendor refunds and reversal entries reduce actuals.
- Received-but-not-billed goods remain a commitment (no accrual in the MVP; decision D16).
- Payments and donor receipts never change `available(L)` (section 3).
- A budget-line amount can be reduced only to `open_commitment + actual`, never below.
- Grant and project totals are sums of their lines; NGO-03 ceilings still apply above them.

### Worked examples (fictional, grant GR-2026-001 in USD)

| # | Situation | Calculation | Result |
|---|---|---|---|
| 1 | Equipment line 35,000; open POs 12,000; posted bills 21,000 | 35,000 − 12,000 − 21,000 | Available 2,000.00 |
| 2 | Same line; new PO 2,500 is confirmed | 2,500 > 2,000 | **Rejected**, short by 500.00 |
| 3 | Travel PO: 10 units × 120 = 1,200 committed; 4 units billed at 120 | Open 1,200 × 6/10 = 720; actual 480 | Line consumption still 1,200 |
| 4 | Supplies PO 4,100,000 KHR confirmed 2026-03-02 at 4,100 KHR/USD; billed in full 2026-03-20 at 4,000 KHR/USD | Commitment 1,000.00 released; actual 1,025.00 | Extra 25.00 must be available or posting is rejected |
| 5 | Vendor refund of 300 on Equipment | Actual 21,000 − 300 | Available rises to 2,300.00 |
| 6 | All 21,000 of Equipment bills are paid | Payment is cash only | Available unchanged at 2,000.00 |
| 7 | Donor pays the first tranche of 60,000 | Receipt is funding received | Availability unchanged; report shows 60,000 received |
| 8 | Two users confirm 1,500 POs on the 2,000 Equipment line at the same moment | Section 8 protocol | Exactly one succeeds; the other is retried and rejected |

## 7. Insufficient-budget and validation cases

`UserError` for an operation that is not allowed now, `ValidationError` for invalid data,
`AccessError` for a missing role (AGENTS.md). Messages state the line, the shortfall and the
currency, and never reveal amounts of lines the user cannot read.

| # | Case | Trigger | Expected behaviour |
|---|---|---|---|
| V1 | PO exceeds available | PO confirmation | Reject the whole PO; no partial reservation |
| V2 | Concurrent POs together exceed available | Simultaneous confirmations | One succeeds; the other is retried and rejected (section 8) |
| V3 | Bill exceeds its PO commitment (price, quantity or FX variance) by more than available | Bill posting | Reject; tolerance is decision D5 |
| V4 | Bill or journal entry with no PO exceeds available | Posting | Reject |
| V5 | Expense line on an NGO-funded document has no budget line, or the category has no approved line | Confirmation / posting | Reject; no unbudgeted spending |
| V6 | Account not allowed for the category | Confirmation / posting | Reject (`ValidationError`) |
| V7 | Missing exchange rate for the conversion date | Confirmation / posting / receipt | Reject; ask finance to enter the rate |
| V8 | Document date outside the allocation's `date_start`–`date_end` window | Confirmation / posting | Reject as ineligible cost |
| V9 | Grant not active, project on hold/closed/cancelled, or budget line not approved | Confirmation / posting | Reject new commitments and actuals; refunds still allowed |
| V10 | Budget line reduced below `open_commitment + actual` | Line edit | Reject |
| V11 | Allocation reduced or cancelled while its budget lines carry commitments or actuals; or reduced below the sum of its approved budget lines | Allocation edit / cancellation | Reject (NGO-03 rule 4 for downstream obligations; rule 5 extended to budget lines) |
| V12 | Company mismatch between document, budget line and grant | Any | Reject (`ValidationError`) |
| V13 | Bill reset to draft or cancelled, restoring a PO commitment that now exceeds available | Reset / cancel | Allow (accounting corrections must not be blocked); line shows negative available and is flagged in the report |
| V14 | PO cancellation, vendor refund, reversal | Any | Always allowed; releases capacity |
| V15 | Mixed grant currencies in one total | Report | Never summed; totals per currency |

## 8. Concurrency risks and transaction requirements

**Risk.** Two transactions read the same availability (2,000), each validates its own 1,500
and both commit, consuming 3,000. A `@api.constrains` aggregate search cannot prevent this:
each transaction validates against a snapshot that does not contain the other's rows.
Under Odoo's `REPEATABLE READ`, taking a row lock alone is also insufficient: a transaction
that waited for the lock still reads its old snapshot after the other commits, unless the
other transaction **updated or deleted** the locked row.

**Operations that consume or reduce capacity:** PO confirmation; quantity/price increases on
a confirmed PO; bill and journal-entry posting; resetting a bill to draft; budget-line amount
reduction or approval; allocation reduction or cancellation (NGO-03).

**Requirements for the implementation issue:**

1. Route every operation above through one server-side service method; no consumption path
   may rely on a button, onchange or view domain.
2. Lock the affected rows in one global order — `ngo.grant`, `project.project`,
   `ngo.project.grant.allocation`, `ngo.budget.line` — each by ascending `id`, using
   parameterized `SELECT … FOR UPDATE` after `flush`, with a code comment stating why raw SQL
   is needed. The same order prevents deadlocks in batch posting.
3. In the same transaction, **update every locked row whose aggregate is validated**
   (`consumption_seq + 1`): the budget line for commitments and actuals; also the allocation
   when a budget line is approved or increased against the allocation amount; and the grant
   and project when an allocation changes against their ceilings. Locking a parent without
   updating it would let two approvals of different new lines both pass on stale snapshots.
   A concurrent transaction that waited on the lock then gets a serialization failure and Odoo
   retries the whole request with a fresh snapshot, where it sees the new consumption.
4. After locking, invalidate the cache and recompute availability from the database, validate,
   and write stored amounts (`ngo_committed_amount`, `ngo_amount`) before returning.
5. Never call `commit()`. The retried request must be idempotent: emails, notifications and
   external calls run only after commit (post-commit hooks).
6. Availability checks see all approved rows through a narrow, commented `sudo()` scoped to the
   locked lines; the error shown to the user exposes only what that user may read.
7. Keep locked sections short. One busy budget line serializes its approvals; that is
   acceptable at NGO volumes and preferable to overspending.
8. Scheduled actions and imports that confirm POs or post moves use the same path.
9. Reports do not lock. One Excel export runs in a single transaction so all sheets share one
   snapshot.
10. Concurrency tests use independent cursors (`registry.cursor()`) in separate threads that
    each commit; a single `TransactionCase` cursor or a test mutex would serialize the race.

## 9. Budget vs Actual report specification

**Parameters:** company (required), reporting period start and end (required), optional grant,
donor, project and category filters, and a flag to include closed grants.

**Rows:** one row per budget line, grouped by grant then project, with a grant subtotal row.
No grand total across grant currencies; a per-currency total is allowed.

| Column | Data source | Rule |
|---|---|---|
| Grant reference | `ngo.grant.code` (proposed) | Falls back to `name` until D9 is decided |
| Donor | `ngo.grant.donor_id.name` | One donor per grant (NGO-03) |
| Project | `project.project.ngo_code` + `name` | From the allocation |
| Expense category | `ngo.budget.category.code` + `name` | From the budget line |
| Allocated budget | `ngo.budget.line.amount` | Approved lines only |
| Outstanding commitments | Open commitment (section 6) | As at the run date (see limitation below) |
| Actual expenditure | Σ `account.move.line.ngo_amount`, posted, accounting date ≤ period end | Cumulative from grant start |
| Actual after period end | Same source, accounting date after period end and ≤ run date | Shown only when the run date is after the period end |
| Available budget | Allocated − commitments − actual − actual after period end | Live availability as at run date; may be negative only through case V13; flagged |
| Donor funding received | Σ inbound `account.payment` with `ngo_grant_id`, `state` in `paid`/`reconciled`, date ≤ period end, in grant currency | Grant subtotal row only; blank on category rows (decision D6) |
| Currency | `ngo.grant.currency_id.name` | ISO code |
| Reporting period | Parameters | `YYYY-MM-DD..YYYY-MM-DD` |

**Optional columns:** actual in period (accounting date within the period), paid to vendors
(outbound payments reconciled with the line's bills), and utilisation % (actual ÷ allocated).

**Limitation.** Odoo stores only current `qty_invoiced`, so commitments for a past period end
cannot be reconstructed exactly. The MVP labels commitments and available budget "as at run
date". The extra column keeps every row reconciling: a bill posted after the period end both
releases its commitment and appears as actual after period end, so availability is never
overstated. Finance keeps the exported workbook for each closed donor period (decision D8).

**Security.** The report runs as the requesting user with normal record rules; it never uses
`sudo()` to compute totals. Donor and funding amounts are restricted to the finance and grant
roles agreed under NGO-02/NGO-03; portal users get no access.

## 10. Proposed Excel export structure

One `.xlsx` workbook per run, file name `budget_vs_actual_<company-code>_<period-end>.xlsx`
(no donor names in the file name).

| Sheet | Contents |
|---|---|
| `Summary` | Company, period, filters, generated at (UTC), generated by, Odoo database name, note that commitments and available budget are as at run date, per-currency totals |
| `Budget vs Actual` | The columns of section 9, one row per budget line, a `row_type` column (`line` / `grant_total`), as in the sample CSV |
| `Commitments` | PO reference, line description, vendor, confirmation date, document currency and amount, rate date, committed (grant currency), billed quantity, open commitment, budget line |
| `Actuals` | Journal entry, line label, accounting date, account code, partner, document currency and amount, rate date, amount (grant currency), budget line |
| `Donor receipts` | Payment reference, date, donor, document currency and amount, amount (grant currency), grant |

Format rules: header row frozen and filterable; amounts written as numbers (not text) with
the grant currency's decimal places; dates as Excel dates; no merged cells in data sheets;
one currency per amount column per row. Cells that begin with `=`, `+`, `-` or `@` coming
from user-entered text are written as text to prevent spreadsheet formula injection. The
generation library and download mechanism are decision D15.

## 11. Sample report (fictional data)

All names, amounts and organisations are fictional. Period `2026-01-01..2026-06-30`, run on
2026-06-30, so the actual-after-period-end column is omitted. The same rows are in
[ngo-04-budget-vs-actual-sample.csv](ngo-04-budget-vs-actual-sample.csv).

Under the NGO-03 MVP rule (allocation currency equals the company currency), a company holds
grants in one currency only. GR-2026-001 belongs to the NGO's fictional USD company and
GR-2026-002 to its fictional EUR company, so these are two report runs shown together to
illustrate per-currency totals.

**GR-2026-001 — Riverbend Foundation — WASH-01 Village Water Points — USD**

| Expense category | Allocated | Commitments | Actual | Available | Funding received |
|---|---:|---:|---:|---:|---:|
| PER Personnel | 40,000.00 | 0.00 | 18,500.00 | 21,500.00 | |
| TRV Travel | 8,000.00 | 1,200.00 | 3,450.00 | 3,350.00 | |
| EQP Equipment | 35,000.00 | 12,000.00 | 21,000.00 | 2,000.00 | |
| SUP Supplies | 12,000.00 | 2,300.00 | 4,780.00 | 4,920.00 | |
| IND Indirect costs | 5,000.00 | 0.00 | 2,340.00 | 2,660.00 | |
| **Grant total (USD)** | **100,000.00** | **15,500.00** | **50,070.00** | **34,430.00** | **60,000.00** |

**GR-2026-002 — Northwind Health Trust — HLT-02 Mobile Clinics — EUR**

| Expense category | Allocated | Commitments | Actual | Available | Funding received |
|---|---:|---:|---:|---:|---:|
| PER Personnel | 25,000.00 | 0.00 | 9,200.00 | 15,800.00 | |
| MED Medical supplies | 15,000.00 | 4,100.00 | 7,650.00 | 3,250.00 | |
| TRV Travel | 6,000.00 | 450.00 | 5,380.00 | 170.00 | |
| IND Indirect costs | 4,000.00 | 0.00 | 1,600.00 | 2,400.00 | |
| **Grant total (EUR)** | **50,000.00** | **4,550.00** | **23,830.00** | **21,620.00** | **25,000.00** |

The two runs are in different currencies, so the sample has no combined total. GR-2026-001
has a USD 120,000 award, of which USD 100,000 is allocated to WASH-01; the 20,000 unallocated
balance belongs to the NGO-03 grant view, not to this project report.

## 12. Sample test scenarios for the implementation issues

Names follow `test_<what>_<when>_<expected>` (AGENTS.md). All use real non-admin users created
with `new_test_user`; the concurrency tests use independent committed transactions.

| Proposed test | Covers |
|---|---|
| `test_budget_line_when_po_exceeds_available_rejects_confirmation` | V1, example 2 |
| `test_budget_line_when_po_partially_billed_keeps_open_commitment` | Example 3 |
| `test_budget_line_when_bill_fx_variance_exceeds_available_rejects_posting` | V3, example 4 |
| `test_budget_line_when_rate_missing_rejects_conversion` | V7 |
| `test_budget_line_when_payment_posted_keeps_available_unchanged` | Example 6 |
| `test_budget_line_when_vendor_refund_posted_increases_available` | V14, example 5 |
| `test_budget_line_when_reduced_below_consumption_rejects_write` | V10 |
| `test_budget_line_when_expense_outside_allocation_window_rejects_posting` | V8 |
| `test_budget_line_when_document_has_no_budget_line_rejects_confirmation` | V5 |
| `test_budget_line_when_concurrent_po_confirmations_exceed_available_accepts_one` | V2, example 8 |
| `test_budget_line_when_concurrent_bill_and_line_reduction_keeps_invariant` | Section 8 |
| `test_budget_report_when_grants_use_different_currencies_totals_per_currency` | V15 |
| `test_budget_report_when_user_lacks_finance_role_raises_access_error` | Section 9 security |
| `test_budget_export_when_text_starts_with_formula_writes_text_cell` | Section 10 |

## 13. Open accounting and currency decisions

Proposed defaults are recommendations, not accepted decisions.

| ID | Question | Proposed default | Owner / gate |
|---|---|---|---|
| D1 | Identify the grant on accounting lines by an explicit budget-line field or by an extra analytic plan? | Explicit `ngo_budget_line_id`; keep the project analytic account | Finance + tech lead; before `ngo_expenses` model work |
| D2 | Source of expense categories: NGO model, product categories or chart of accounts? | NGO model mapped to allowed expense accounts | Finance; before budget-line implementation |
| D3 | Untaxed amounts, or include non-recoverable taxes such as VAT the NGO cannot reclaim? | Untaxed, plus non-recoverable tax once tax setup is confirmed | Finance; before enforcement |
| D4 | Exchange-rate source and treatment of realised FX gains/losses | Odoo company rates entered by finance; FX gains/losses excluded from grant cost; donor-mandated rates (for example a donor's monthly rate) need a separate design | Finance; before multi-currency enforcement |
| D5 | Tolerance for bill vs PO variance | No tolerance; any excess must fit availability | Finance; before bill-posting enforcement |
| D6 | Should spending be capped by funds actually received (cash-backed), and how are receipts split per project/category? | No cap; receipts shown on the grant row only | Finance + grants lead |
| D7 | Accounting for donor receipts: grant link on the payment only, or deferred income / grant receivable accounts with revenue recognition? | Grant link on inbound payment; income recognition policy decided by finance | Finance; before receipts reporting |
| D8 | Historical commitments: archived exports or a commitment event ledger? | Archived exports in MVP; ledger if donors require re-runs of past periods | Reporting owner |
| D9 | Add a unique `code` to `ngo.grant` as the grant reference? | Yes, with a reviewed backfill for existing grants | Grants lead; schema change with upgrade test |
| D10 | Indirect costs: manual budget line or rate-based calculation? | Manual line in MVP | Finance |
| D11 | Do `hr_expense` reports and payroll count, and when are they commitments? | Count when posted; approved-not-posted expense reports are a later commitment source | Finance + Expenses owner |
| D12 | Budget revisions between categories and donor approval thresholds | Revisions need an approved amendment; thresholds per donor agreement | Grants lead |
| D13 | Allow grants in a currency other than the company currency (lifting the NGO-03 restriction)? | Not in MVP; rules 2–3 of section 5 already define conversion | Finance; requires amendment of NGO-03 |
| D14 | Donor reporting periods that differ from fiscal periods | Report on arbitrary date ranges; no fiscal-period lock dependency | Finance + reporting |
| D15 | Excel library and delivery (download vs attachment) | Confirm a library shipped in the pinned image during implementation; download through an authenticated controller or report action | Tech lead |
| D16 | Accrue received-not-billed goods at period end? | No; they stay commitments | Finance |

## 14. Out of scope and follow-up issues

Not done here and not claimed: no models, fields, views, security groups, reservation logic,
accounting entries, Excel generation or migrations. Proposed follow-up issues, once the
decisions above are accepted:

1. Budget categories and budget lines on allocations (after NGO-03 lands).
2. Commitment and actual enforcement on purchase orders and vendor bills, with the section 8
   locking protocol and concurrency tests.
3. Donor receipt linkage on inbound payments.
4. Budget vs Actual report and Excel export in `ngo_reporting`.
