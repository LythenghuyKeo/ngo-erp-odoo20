# NGO-04: Grant budget and donor reporting

**Status:** Proposed. Requirements and design only. No code exists for it.
**Builds on:** [NGO-03](ngo-03-project-grant-design.md) and the
[NGO-07 contract](ngo-07-grant-project-contract.md). Everything that uses
`ngo.project.grant.allocation` is a plan.
**Refines:** the accounting and budget-enforcement decisions in
[architecture.md](../architecture.md#8-open-decisions).

## 1. Scope and requester decisions

This design says how the system tracks allocated budget, commitments, actual spending and
remaining funding. It also defines the Budget vs Actual report and its Excel export.

Confirmed by the requester on 2026-11-04:

| Topic | Decision |
|---|---|
| Budget level | Budget lines per allocation and expense category. Availability is checked per line. |
| Actuals and receipts | From Odoo Community Accounting: posted vendor bills and journal items, and posted inbound donor payments. |
| Currency | Convert from the document currency to the grant currency at the transaction date. |
| Sample | Markdown tables (section 11). |

## 2. What the Odoo image provides

Checked in `odoo:20.0-20261015`. No database was touched.

| Finding | Consequence |
|---|---|
| `account`, `analytic`, `purchase`, `hr_expense`, `project_account`, `project_purchase` are present. | Commitments and actuals can come from Purchase and Accounting. |
| No `account_budget` addon. | Budget lines must be an NGO model. |
| `purchase.order.state`: `draft`, `sent`, `to approve`, `purchase`, `cancel`. `date_approve` is set on confirmation. | State `purchase` is the commitment trigger. `date_approve` is the conversion date. |
| `purchase.order.line` stores `price_subtotal`, `qty_invoiced`, `qty_received`, `analytic_distribution`. | Open commitment = ordered minus billed quantity. |
| `account.move.state`: `draft`, `posted`, `cancel`. | Only posted moves are actuals. |
| `account.move.line` has `parent_state`, `balance`, `amount_currency`, `currency_id`, `analytic_distribution`. | Amount and document currency are available per item. |
| Journal items convert at `invoice_date or date`. | Our conversion date must match the one Odoo used for `balance`. |
| `account.payment`: `payment_type`, `partner_type`, `state`, `date`, `amount`. | Donor receipts are inbound payments. They have no grant link. |
| `res.currency._get_rates()` falls back to the earliest later rate, then to 1.0. | Odoo never fails on a missing rate. We must require an explicit rate. |
| Use `_convert()`, `round()`, `compare_amounts()`, `is_zero()`. | Never hand-roll rounding. |
| Cursors use `REPEATABLE READ`. A request is retried up to 5 times after a serialization error. | Concurrency control must work with snapshots and retries (section 8). |

The existing grant has `amount` (the award ceiling) and `currency_id`. Nothing records money
received or spent, and it has no code, company, project link or budget link.

## 3. Financial concepts

Each concept has one source and one effect. Never net them against each other or rename them.

| Concept | Meaning | Source | Counted when | Effect on available budget |
|---|---|---|---|---|
| Award ceiling | Total the donor agreed to fund | `ngo.grant.amount` | Grant activated | None. Caps allocations. |
| Allocated budget | Part of an allocation assigned to a category | `ngo.budget.line.amount` (new) | Line approved | Sets the line capacity |
| Commitment | Promise to pay a vendor, not yet billed | Confirmed PO lines linked to a budget line | PO state `purchase` | Reduces availability until billed or cancelled |
| Actual expenditure | Cost recognized for the grant | Posted journal items on expense accounts, linked to a budget line | Bill or entry posted | Reduces availability for good. Refunds and reversals offset. |
| Payment | Cash paid to a vendor | Outbound `account.payment` | `paid` or `reconciled` | None. Already counted when billed. |
| Donor receipt | Cash received from the donor | Inbound `account.payment` linked to the grant | `paid` or `reconciled` | None in the MVP. Shown as funding received (D6). |

## 4. Proposed data model

Owners: `ngo_expenses` and `ngo_procurement` for enforcement, `ngo_reporting` for the report.
Field names are provisional.

### `ngo.budget.category` (new)

| Field | Type | Rule |
|---|---|---|
| `code` | Char | Required, uppercase, unique per company (for example `EQP`). |
| `name` | Char | Required. |
| `company_id` | Many2one `res.company` | Required. |
| `account_ids` | Many2many `account.account` | Expense accounts allowed for this category. Posting to another account is rejected (D2). |
| `active` | Boolean | Archive, do not delete, once used. |

### `ngo.budget.line` (new)

| Field | Type | Rule |
|---|---|---|
| `allocation_id` | Many2one allocation, `ondelete='restrict'` | Required. Gives project, grant, company, currency. |
| `category_id` | Many2one `ngo.budget.category` | Required. Unique per allocation. |
| `grant_id`, `project_id`, `company_id`, `currency_id` | Stored related, read-only | `currency_id` is the grant currency. |
| `amount` | Monetary | Required, finite, 0 or more. Sum of approved lines <= allocation `amount`. |
| `state` | Selection | `draft`, `approved`, `closed`. Changed by the server only. |
| `committed_amount`, `actual_amount`, `available_amount` | Computed Monetary, not stored | See section 6. Read access is restricted like the line. |
| `consumption_seq` | Integer, hidden | Incremented by every consuming transaction (section 8). The allocation, grant and project need the same field. |

### Fields on standard models (`_inherit`)

| Model | Field | Rule |
|---|---|---|
| `purchase.order.line` | `ngo_budget_line_id` | Required on NGO-funded lines before confirmation. Same company. Account allowed by the category. Quantity above zero. |
| `purchase.order.line` | `ngo_committed_amount`, `ngo_commitment_date` | Written once at confirmation: untaxed subtotal in grant currency, converted at `date_approve`. |
| `account.move.line` | `ngo_budget_line_id` | Required on expense lines of NGO-funded bills and entries. One budget line per item. Split lines to co-fund. |
| `account.move.line` | `ngo_amount`, `ngo_rate_date` | Written at posting. Never recomputed after later rate edits. |
| `account.payment` | `ngo_grant_id` | Optional. Inbound donor payments only. Partner must be the grant donor (D7). |
| `ngo.grant` | `code` | Required, unique per company. The grant reference (D9). |

Project analytic distributions stay as Odoo computes them, so standard project profitability keeps
working. `ngo_budget_line_id` identifies grant and category. A check requires the project's
analytic account in the line's distribution.

## 5. Currency rules

1. Every budget line, commitment and actual is in the **grant currency**. Different grant
   currencies are never added. Totals are per currency.
2. If the document currency equals the grant currency, use the document amount (`price_subtotal`,
   `amount_currency`) as is. Do not round-trip through the company currency.
3. Otherwise use `res.currency._convert()` from the document currency to the grant currency, for
   the grant's company, at:
   - commitment: `purchase.order.date_approve` (company timezone);
   - actual: the date Odoo used (`invoice_date` for bills and refunds, else `date`);
   - donor receipt: `account.payment.date`.
4. If the grant currency equals the company currency and the document is foreign, use the posted
   `balance`. It is already converted at that date.
5. **Reject** the operation if currencies differ and no `res.currency.rate` exists on or before
   the conversion date. Odoo's silent fallback is not acceptable for donor money.
6. Round each converted amount once in the grant currency and store it. Build every total from
   stored rounded amounts, so report rows match the details. Compare with `compare_amounts()`.
7. Later rate edits do not change stored commitments or actuals.
8. Realized FX gains and losses on paying a bill are treasury results, not grant cost, unless the
   donor agreement says otherwise (D4).
9. NGO-03 limits allocations to grants in the company currency in the MVP. Rule 4 covers that
   case. Rules 2 and 3 let us lift the limit later without changing the report (D13).

## 6. Availability rules

For each approved budget line `L`, in the grant currency:

```text
open_commitment(L)  = sum over confirmed PO lines linked to L of
                        ngo_committed_amount * max(0, product_qty - qty_invoiced) / product_qty
                        (NGO-funded lines with product_qty = 0 are rejected at confirmation)
actual(L, to D)     = sum of ngo_amount of posted journal items linked to L, accounting date <= D
                        (debits positive; refunds and reversals negative)
available(L)        = L.amount - open_commitment(L) - actual(L, today)
```

- A commitment is released at the amount it reserved, in proportion to the billed quantity. It is
  never re-converted. The bill's own converted amount becomes the actual.
- A cancelled PO, or a PO line cancelled before billing, releases its commitment.
- Draft and cancelled moves never count. Vendor refunds and reversals reduce actuals.
- Goods received but not billed stay a commitment. There is no accrual in the MVP (D16).
- Payments and donor receipts never change `available(L)`.
- A line amount can be reduced only down to `open_commitment + actual`.
- Grant and project totals are sums of their lines. The NGO-03 ceilings still apply above them.

### Worked examples (fictional, grant GR-2026-001, USD)

| # | Situation | Calculation | Result |
|---|---|---|---|
| 1 | Equipment line 35,000. Open POs 12,000. Posted bills 21,000. | 35,000 - 12,000 - 21,000 | Available 2,000.00 |
| 2 | Same line. A new PO of 2,500 is confirmed. | 2,500 > 2,000 | **Rejected**, short by 500.00 |
| 3 | Travel PO: 10 units x 120 = 1,200 committed. 4 units billed at 120. | Open 1,200 x 6/10 = 720. Actual 480. | Consumption stays 1,200 |
| 4 | Supplies PO 4,100,000 KHR confirmed 2026-03-02 at 4,100 KHR/USD. Billed in full 2026-03-20 at 4,000. | Commitment 1,000.00 released. Actual 1,025.00. | The extra 25.00 must be available, or posting is rejected |
| 5 | Vendor refund of 300 on Equipment. | Actual 21,000 - 300 | Available rises to 2,300.00 |
| 6 | All 21,000 of Equipment bills are paid. | Payment is cash only. | Available stays 2,000.00 |
| 7 | Donor pays the first tranche, 60,000. | Receipt is funding received. | Availability unchanged. Report shows 60,000 received. |
| 8 | Two users confirm 1,500 POs on the 2,000 line at the same moment. | Section 8 protocol | Exactly one succeeds. The other is retried and rejected. |

## 7. Validation cases

Use `UserError` for an operation not allowed now, `ValidationError` for invalid data and
`AccessError` for a missing role. Messages name the line, the shortfall and the currency. They
never reveal amounts of lines the user cannot read.

| # | Case | Trigger | Expected |
|---|---|---|---|
| V1 | PO exceeds available | PO confirmation | Reject the whole PO. No partial reservation. |
| V2 | Concurrent POs together exceed available | Simultaneous confirmations | One succeeds. The other is retried and rejected. |
| V3 | Bill exceeds its PO commitment (price, quantity or FX) by more than available | Bill posting | Reject. Tolerance is D5. |
| V4 | Bill or entry with no PO exceeds available | Posting | Reject |
| V5 | Expense line on an NGO-funded document has no budget line, or the category has no approved line | Confirmation, posting | Reject. No unbudgeted spending. |
| V6 | Account not allowed for the category | Confirmation, posting | Reject (`ValidationError`) |
| V7 | No exchange rate for the conversion date | Confirmation, posting, receipt | Reject. Finance enters the rate. |
| V8 | Document date outside the allocation's `date_start`-`date_end` | Confirmation, posting | Reject as ineligible cost |
| V9 | Grant not active, project on hold, closed or cancelled, or line not approved | Confirmation, posting | Reject new commitments and actuals. Refunds still allowed. |
| V10 | Line reduced below `open_commitment + actual` | Line edit | Reject |
| V11 | Allocation reduced or cancelled while its lines carry commitments or actuals, or reduced below the sum of its approved lines | Allocation edit, cancellation | Reject |
| V12 | Company mismatch between document, line and grant | Any | Reject (`ValidationError`) |
| V13 | Bill reset to draft or cancelled, restoring a commitment that now exceeds available | Reset, cancel | Allow. Accounting fixes must not be blocked. The line shows negative available and is flagged in the report. |
| V14 | PO cancellation, vendor refund, reversal | Any | Always allowed. Releases capacity. |
| V15 | Mixed grant currencies in one total | Report | Never summed. Totals per currency. |

## 8. Concurrency risks and transaction requirements

**Risk.** Two transactions both read availability of 2,000. Each checks its own 1,500. Both commit
and 3,000 is used. A `@api.constrains` aggregate search cannot stop this, because each transaction
sees a snapshot without the other's rows. Under `REPEATABLE READ`, a row lock alone is also not
enough. A transaction that waited for the lock still reads its old snapshot, unless the other
transaction **updated or deleted** the locked row.

**Operations that use or reduce capacity:** PO confirmation. Quantity or price increase on a
confirmed PO. Bill and entry posting. Resetting a bill to draft. Budget-line reduction or
approval. Allocation reduction or cancellation (NGO-03).

**Requirements:**

1. Send every operation above through one server-side service method. No path may rely on a
   button, onchange or view domain.
2. Lock rows in one global order: `ngo.grant`, `project.project`,
   `ngo.project.grant.allocation`, `ngo.budget.line`. Within each, lock by ascending `id`. Use
   parameterized `SELECT ... FOR UPDATE` after `flush`. Comment why raw SQL is needed. The fixed
   order prevents deadlocks in batch posting.
3. In the same transaction, **update every locked row whose aggregate is checked**
   (`consumption_seq + 1`):
   - the budget line, for commitments and actuals;
   - the allocation, when a line is approved or increased against the allocation amount;
   - the grant and project, when an allocation changes against their ceilings.
   Locking a parent without updating it lets two approvals of different new lines both pass on
   stale snapshots. A transaction that waited then gets a serialization failure. Odoo retries the
   whole request with a fresh snapshot and sees the new consumption.
4. After locking, invalidate the cache, recompute availability from the database, validate, and
   write the stored amounts (`ngo_committed_amount`, `ngo_amount`) before returning.
5. Never call `commit()`. A retried request must be safe to repeat. Run emails, notifications and
   external calls only after commit.
6. The availability check sees all approved rows through a narrow, commented `sudo()` limited to
   the locked lines. The error shown exposes only what the user may read.
7. Keep locked sections short. One busy line serializes its approvals. That is fine at NGO
   volumes and better than overspending.
8. Scheduled actions and imports that confirm POs or post moves use the same path.
9. Reports do not lock. One Excel export runs in one transaction, so all sheets share a snapshot.
10. Concurrency tests use independent cursors (`registry.cursor()`) in separate threads that each
    commit. A single `TransactionCase` cursor or a test mutex would hide the race.

## 9. Budget vs Actual report

**Parameters:** company (required), period start and end (required), optional grant, donor,
project and category filters, and a flag to include closed grants.

**Rows:** one per budget line, grouped by grant then project, with a grant subtotal row. No grand
total across currencies. A per-currency total is allowed.

| Column | Source | Rule |
|---|---|---|
| Grant reference | `ngo.grant.code` (proposed) | Falls back to `name` until D9 is decided |
| Donor | `ngo.grant.donor_id.name` | One donor per grant |
| Project | `ngo_code` + `name` | From the allocation |
| Expense category | Category `code` + `name` | From the budget line |
| Allocated budget | `ngo.budget.line.amount` | Approved lines only |
| Outstanding commitments | Open commitment (section 6) | As at the run date |
| Actual expenditure | Sum of `ngo_amount`, posted, accounting date <= period end | Cumulative from grant start |
| Actual after period end | Same, date after period end and <= run date | Shown only when the run date is after the period end |
| Available budget | Allocated - commitments - actual - actual after period end | Live, as at run date. Negative only through V13, and flagged. |
| Donor funding received | Sum of inbound `account.payment` with `ngo_grant_id`, `paid` or `reconciled`, date <= period end | Grant subtotal row only. Blank on category rows (D6). |
| Currency | `ngo.grant.currency_id.name` | ISO code |
| Reporting period | Parameters | `YYYY-MM-DD..YYYY-MM-DD` |

**Optional columns:** actual in period, paid to vendors (outbound payments reconciled with the
line's bills), and utilization % (actual / allocated).

**Limitation.** Odoo keeps only the current `qty_invoiced`. Commitments for a past period end
cannot be rebuilt exactly. The MVP labels commitments and available budget "as at run date". The
extra column keeps rows reconciling: a bill posted after the period end releases its commitment
and shows as actual after period end, so availability is never overstated. Finance keeps the
exported workbook for each closed donor period (D8).

**Security.** The report runs as the requesting user with normal record rules. It never uses
`sudo()` for totals. Donor and funding amounts are limited to the finance and grant roles agreed
in NGO-02 and NGO-03. Portal users get no access.

## 10. Excel export

One `.xlsx` per run, named `budget_vs_actual_<company-code>_<period-end>.xlsx`. No donor names in
the file name.

| Sheet | Contents |
|---|---|
| `Summary` | Company, period, filters, generated at (UTC), generated by, database name, a note that commitments and available budget are as at run date, per-currency totals |
| `Budget vs Actual` | The section 9 columns, one row per budget line, plus a `row_type` column (`line` or `grant_total`) |
| `Commitments` | PO reference, line description, vendor, confirmation date, document currency and amount, rate date, committed (grant currency), billed quantity, open commitment, budget line |
| `Actuals` | Journal entry, line label, accounting date, account code, partner, document currency and amount, rate date, amount (grant currency), budget line |
| `Donor receipts` | Payment reference, date, donor, document currency and amount, amount (grant currency), grant |

Format:

- Header row frozen and filterable.
- Amounts are numbers, not text, with the grant currency's decimals. Dates are Excel dates.
- No merged cells in data sheets. One currency per amount column per row.
- User text starting with `=`, `+`, `-` or `@` is written as text, to block formula injection.
- Library and download method: D15.

## 11. Sample report (fictional)

All names and amounts are fictional. Period `2026-01-01..2026-06-30`, run on 2026-06-30, so the
actual-after-period-end column is omitted.

Under the NGO-03 MVP rule, a company holds grants in one currency. GR-2026-001 belongs to a
fictional USD company and GR-2026-002 to a fictional EUR company. These are two runs shown
together to illustrate per-currency totals.

**GR-2026-001, Riverbend Foundation, WASH-01 Village Water Points, USD**

| Expense category | Allocated | Commitments | Actual | Available | Funding received |
|---|---:|---:|---:|---:|---:|
| PER Personnel | 40,000.00 | 0.00 | 18,500.00 | 21,500.00 | |
| TRV Travel | 8,000.00 | 1,200.00 | 3,450.00 | 3,350.00 | |
| EQP Equipment | 35,000.00 | 12,000.00 | 21,000.00 | 2,000.00 | |
| SUP Supplies | 12,000.00 | 2,300.00 | 4,780.00 | 4,920.00 | |
| IND Indirect costs | 5,000.00 | 0.00 | 2,340.00 | 2,660.00 | |
| **Grant total (USD)** | **100,000.00** | **15,500.00** | **50,070.00** | **34,430.00** | **60,000.00** |

**GR-2026-002, Northwind Health Trust, HLT-02 Mobile Clinics, EUR**

| Expense category | Allocated | Commitments | Actual | Available | Funding received |
|---|---:|---:|---:|---:|---:|
| PER Personnel | 25,000.00 | 0.00 | 9,200.00 | 15,800.00 | |
| MED Medical supplies | 15,000.00 | 4,100.00 | 7,650.00 | 3,250.00 | |
| TRV Travel | 6,000.00 | 450.00 | 5,380.00 | 170.00 | |
| IND Indirect costs | 4,000.00 | 0.00 | 1,600.00 | 2,400.00 | |
| **Grant total (EUR)** | **50,000.00** | **4,550.00** | **23,830.00** | **21,620.00** | **25,000.00** |

The runs use different currencies, so there is no combined total. GR-2026-001 has a USD 120,000
award. USD 100,000 is allocated to WASH-01. The other 20,000 belongs to the NGO-03 grant view,
not to this project report.

## 12. Proposed tests

Names follow `test_<what>_<when>_<expected>`. Use real non-admin users (`new_test_user`).
Concurrency tests use independent committed transactions.

| Test | Covers |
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

## 13. Open decisions

Defaults are recommendations, not accepted decisions.

| ID | Question | Default | Owner / gate |
|---|---|---|---|
| D1 | Identify the grant on accounting lines by an explicit budget-line field or an extra analytic plan? | Explicit `ngo_budget_line_id`. Keep the project analytic account. | Finance + tech lead, before `ngo_expenses` model work |
| D2 | Source of expense categories: NGO model, product categories or chart of accounts? | NGO model mapped to allowed expense accounts | Finance, before budget lines |
| D3 | Untaxed amounts, or include non-recoverable tax such as VAT? | Untaxed, plus non-recoverable tax once tax setup is confirmed | Finance, before enforcement |
| D4 | Exchange-rate source, and treatment of realized FX gains and losses | Company rates entered by finance. FX gains and losses excluded from grant cost. Donor-mandated rates need a separate design. | Finance, before multi-currency enforcement |
| D5 | Tolerance for bill vs PO variance | None. Any excess must fit availability. | Finance, before bill-posting enforcement |
| D6 | Cap spending by funds actually received? How are receipts split per project and category? | No cap. Receipts shown on the grant row only. | Finance + grants lead |
| D7 | Donor receipts: grant link on the payment only, or deferred income and grant receivable accounts? | Grant link on the inbound payment. Finance decides income recognition. | Finance, before receipts reporting |
| D8 | Historical commitments: archived exports or an event ledger? | Archived exports in the MVP. Ledger if donors need past periods re-run. | Reporting owner |
| D9 | Add a unique `code` to `ngo.grant`? | Yes, with a reviewed backfill | Grants lead. Schema change with upgrade test. |
| D10 | Indirect costs: manual line or rate-based? | Manual line | Finance |
| D11 | Do `hr_expense` reports and payroll count, and when are they commitments? | Count when posted. Approved-not-posted reports are a later commitment source. | Finance + Expenses owner |
| D12 | Budget revisions between categories, and donor approval thresholds | Revisions need an approved amendment. Thresholds follow the donor agreement. | Grants lead |
| D13 | Allow grants in a non-company currency (lift the NGO-03 limit)? | Not in the MVP. Section 5 rules 2 and 3 already define conversion. | Finance. Needs an NGO-03 amendment. |
| D14 | Donor reporting periods that differ from fiscal periods | Report on any date range. No fiscal-period lock. | Finance + reporting |
| D15 | Excel library and delivery | Use a library shipped in the pinned image. Download through an authenticated controller or report action. | Tech lead |
| D16 | Accrue received-not-billed goods at period end? | No. They stay commitments. | Finance |

## 14. Out of scope and follow-up

This design adds no models, fields, views, groups, reservation logic, accounting entries, Excel
generation or migrations. Proposed follow-up issues, once the decisions are accepted:

1. Budget categories and budget lines on allocations (after NGO-03 lands).
2. Commitment and actual enforcement on purchase orders and vendor bills, with the section 8
   locking protocol and concurrency tests.
3. Donor receipt link on inbound payments.
4. Budget vs Actual report and Excel export in `ngo_reporting`.
