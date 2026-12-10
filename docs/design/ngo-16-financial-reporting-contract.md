# NGO-16: Financial Reporting Data Contract

Issue: [#21](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/21). Baseline: 8a02844. Policy decisions confirmed by the requester on 2026-11-21.

## 1. Scope

This contract, a fictional CSV worksheet, a standard-library Decimal validator and its tests cover the documentation and reconciliation part of NGO-16. They are not an Odoo report, export, accounting adapter, approval workflow or authorization mechanism. Nothing connects to a database or changes records. A passing check proves the worksheet's arithmetic and links, not that the accounting data is genuine or complete.

Dependencies:

- Implemented: grants, projects, allocations, allocation events.
- Merged as specs only: NGO-04 (proposal), NGO-12 (category spec).
- Not merged: category, budget and expense code, and NGO-15 procurement.
- A future report must show missing sources as unavailable, never as zero.

## 2. Policies

- **One company, one currency per worksheet,** with declared decimal places. No FX and no cross-company or cross-currency totals. Separate files are never summed.
- **Current state only.** `as_of` must equal `extracted_on`. Historical rebuilds are rejected. An archived sample is an example snapshot, not proof Odoo can rebuild past balances.
- **Actual** is posted vendor expense lines plus their linked posted credits or reversals. It includes documented non-recoverable tax on an approved expense account, attributed to the same budget line. It excludes recoverable VAT, manual journals, stock valuation and FX. The tax breakdown comes from the source; tax rates are never guessed.
- **Commitments** use the same cost basis: net cost plus documented non-recoverable tax. Only posted, attributed bills and credits convert commitments. Native `qty_invoiced` is not used because it includes draft bills in pinned Odoo 20.
- **Releases.** A partial release is a retained amount. A final release or cancellation is an approved closure: open stays zero after later credits, while Actual still falls.
- **Paid** is attributed vendor cash, including partial payments and gross cash tax. Cash refunds reduce Paid. Credit offsets, write-offs, transfers and FX are not cash. **Received** is attributed donor cash at grant level, minus donor refunds. Neither changes spending or Available, and receipts do not cap spending.
- **Overbilling.** Full eligible overbilling is Actual. Report negative availability and overbilling. Never clamp Actual or Available to zero. This read-only tool does not block posting.
- **Approvals.** Awards, allocations, budgets and releases need an approval reference, date, actor and role. Grant Approver approves awards. Funding Approver approves allocations, budgets and releases. Unverified legacy awards are excluded. Approved closed grants stay in totals. A writable state alone is not evidence. CSV roles are declarations, not authorization; a future extractor must check immutable evidence under normal Odoo access.

These choices override conflicting NGO-04 advice for this contract only. They do not change the older spec or unmerged addons.

## 3. Sources

| Measure | Source | Conditions |
|---|---|---|
| Award | `ngo.grant` amount, currency, company, approval | Verified approval; Active or Closed |
| Allocation | `ngo.project.grant.allocation` amount and decision event | Currently Approved; grant and project pair; approval evidence; eligibility window |
| Budget | Future category budget on the allocation (not project `ngo_budget_amount`) | Approved amount; Funding Approver evidence; category and allocation link |
| Open commitment | Future projection of approved `purchase.order.line` plus approved releases and closures | Confirmed or cancelled with closure; explicit budget line; eligible cost basis; posted-only attributions |
| Actual | `account.move.line`, move posted, type `in_invoice` or `in_refund` or a linked reversal | Approved expense account; one explicit budget; accounting date on or before extraction; matching company and currency |
| Paid | Cash attribution backed by `account.partial.reconcile` and a cash or payment journal | Posted cash for an original posted bill; no non-cash offsets; unique source |
| Received | Grant or donor attribution of `account.payment` | Inbound donor cash or refund; grant level only, never repeated per project or category |
| Available | Approved budget minus Actual minus open commitments | Same company, currency and cutoff |

Native source checked: Odoo 20.0-20261015, revision 49529f034a60e4e9838e08e0a5616e5f2f38c601. Account and Purchase source is shipped but not installed by this branch. No NGO accounting attribution exists yet. Move states are draft, posted, cancel. Purchase states are draft, sent, to approve, purchase, cancel. Payment status alone does not prove cash or grant attribution.

Grant, project and category IDs identify dimensions, never labels. Category identity is company-scoped, and archived categories stay reportable. Model ownership needs reconciling: NGO-12 puts categories in NGO Grants, unmerged code puts them in NGO Projects, and allocations belong to NGO Projects.

## 4. Equations and corrections

For commitment K and budget line L, in company currency:

```text
C = approved net PO cost + nonrecoverable tax
B = eligible posted bills - linked posted credits/reversals
R = approved partial releases
Open(K)       = 0 if final closure exists, else max(0, C - B - R)
Overbilled(K) = max(0, B - C)
Actual(L)     = eligible posted bill costs - linked credit/reversal costs
Available(L)  = ApprovedBudget(L) - Actual(L) - sum(Open(K) on L)
Paid(L)       = gross cash settlements of L's bills - linked cash refunds
Received(G)   = donor cash receipts for grant G - linked donor refunds
```

Rules:

- Paid includes cash for `eligible=no` bills, because cash moved even though the cost is excluded from Actual.
- Net settlements after refunds cannot exceed the original gross bill. Repayment after a refund is allowed.
- Cumulative partial releases cannot exceed C or follow a final closure. Later bills may still exceed C minus releases; report the real cost and do not invalidate the earlier release.
- Grant totals add each budget's Budget, Open, Actual, Paid, Available and Overbilled once. Award and Allocation are ceilings, not spending or income. Received appears once per grant. Allocation totals cannot exceed Award, and budget totals cannot exceed their allocation.
- Duplicate source lines and split attribution of one row are rejected in v1. Split funding needs a verified allocation ledger first.
- Credits and reversals reference an original posted bill, inherit its budget and commitment, and cannot credit more than its net, non-recoverable and recoverable components. A reversal reverses the whole bill and cannot follow earlier credits.
- Draft or cancelled bills and corrections count as zero, not negative.
- A cash refund links to its original cash event and cannot exceed it. Cash can exceed remaining Actual after a credit while the refund is unpaid; that is not new spending.
- Costs and commitments must fall inside the allocation's inclusive eligibility window, which sits inside the grant's. Corrections and refunds may come after the window, but not before the original or after extraction. Future-dated facts are rejected, not dropped. Available has no period filter; it is cumulative.
- Late or backdated corrections and past posting-state changes need archived snapshots or an effective-dated ledger in a future change.

Consumers must supply company, currency and extraction date. Optional grant, project and category selectors use stable IDs and pick budgets through their allocation. Recompute selected totals and label them as selected-scope. Award, allocation and grant receipts stay whole-grant measures and are never split or repeated per category. An optional period view may filter cash and accounting dates but must not call that cumulative Available or imply historical commitments. The v1 validator checks the whole declared snapshot and has no filter or history command.

## 5. Worksheet schema v1

The CSV has an exact header, one record per row, decimal strings and ISO dates. These are errors:

- unknown, missing or duplicate columns, and blank records;
- populated fields a record type does not use;
- invalid references, duplicate IDs or source keys;
- non-finite amounts and excess decimal places.

Amounts are non-negative; the record kind sets the sign. Only `expected_actual` and `expected_available` may be negative. Places are declared metadata, not FX. The validator never rounds and uses no floats or tolerance.

Columns, in order: `record_type`, `id`, `parent_id`, `reference_id`, `commitment_id`, `source_id`, `company`, `currency`, `places`, `as_of`, `extracted_on`, `mode`, `project`, `category`, `state`, `date`, `start`, `end`, `approval_ref`, `approval_actor`, `approval_role`, `approved_on`, `eligible`, `move_type`, `account_id`, `account_kind`, `eligibility_ref`, `tax_ref`, `amount`, `nonrecoverable_tax`, `recoverable_tax`, then `expected_award`, `expected_allocation`, `expected_budget`, `expected_open`, `expected_actual`, `expected_paid`, `expected_received`, `expected_available`, `expected_overbilled`.

| record_type | Parent | State and notes | source_id namespace |
|---|---|---|---|
| grant | none | active or closed; approval; start, end; amount | `ngo.grant` |
| allocation | grant | approved; Funding Approver; project; start, end | `ngo.project.grant.allocation` |
| budget | allocation | approved; Funding Approver; category | `ngo.budget.line` |
| commitment | budget | purchase or cancel; date; amount and tax | `purchase.order.line` |
| bill | budget (optional `commitment_id`) | draft, posted or cancel; date; eligible yes or no; amount and tax | `account.move.line` |
| credit, reversal | budget; `reference_id` is the original bill | same states and eligibility as bill | `account.move.line` |
| release | commitment | approved; date; Funding Approver | `ngo.release` |
| closure | commitment | released or cancelled; amount 0; Funding Approver | `ngo.closure` |
| payment | original posted bill | posted; date; amount | `cash.settlement` |
| payment_refund | original payment | posted | `cash.refund` |
| receipt | grant | posted | `donor.receipt` |
| receipt_refund | original receipt | posted | `donor.refund` |
| expected_budget | budget | all six budget measures, no source | none |
| expected_grant | grant | all nine measures, no source | none |

Row rules:

- Every row carries the same `company`, `currency`, `places`, `as_of` and `extracted_on`, and `mode` is `current`.
- IDs and source IDs are stable, non-blank tokens. A source ID is `namespace:positive-integer`; other suffixes (such as split suffixes) are rejected.
- Bills, credits and reversals need `move_type`, `account_id`, `account_kind` (expense or other) and `eligibility_ref`. An eligible cost needs an approved expense account.
- Move types: bills `in_invoice`, credits `in_refund`, linked reversals `in_refund` or `entry`. Unlinked manual entries are unsupported.
- Corrections must match the original's budget, eligibility, account and evidence.
- Positive `nonrecoverable_tax` needs a `tax_ref`; zero needs it blank. References declare evidence but cannot prove approval or inspect tax setup.
- Approved ceilings use `approved_on` instead of `date`. Releases and closures have both. A parent approval cannot come after a child's cost or approval, and receipts cannot precede grant approval. Actor, role and source authenticity need a future trusted extractor.
- Expected rows are an independent oracle, exactly one per budget and grant. Missing, extra, duplicate or wrong rows fail. The validator never generates them. The sample uses literal totals and the tests add hand-calculated scenarios.

### Sample worksheet (fictional)

| Budget | Approved | Open | Actual | Paid | Available | Overbilled |
|---|---:|---:|---:|---:|---:|---:|
| B1: taxed partial billing, credit, partial release | 600 | 200 | 88 | 45 | 312 | 0 |
| B2: overbilling and partial credit | 200 | 0 | 240 | 0 | -40 | 40 |
| B3: final release then credit, direct bill and reversal, cash for excluded cost | 300 | 0 | 40 | 40 | 260 | 0 |
| B4: zero budget, cancelled PO with a retained posted bill | 0 | 0 | 10 | 3 | -10 | 0 |

- **G1:** Award 2,000; Allocation 1,500; Budget 1,100; Open 200; Actual 368; Paid 85; Received 650 (700 less a 50 refund); Available 532; Overbilled 40.
- **G2** (approved, closed): Award 500; Allocation 400; Budget 0; Open 0; Actual 10; Paid 3; Received 100; Available -10; Overbilled 0.

G1 and G2 are separate expectations, not a combined total. Tax and cash assumptions appear in each source row.

## 6. Security and limits

- The validator reads one local file. It uses no ORM, SQL, `sudo()`, writes or network. Its checks keep relationships consistent but do not control access to files a caller already has.
- Samples contain no personal data. Errors name rows and rules and never echo source text or amounts.
- A future extractor must respect the user's companies, source ACLs and parent access, fail when a source is unavailable instead of showing partial totals, and expose no broadly readable `sudo()` fields.
- Not covered here, and needing future Odoo tests: direct ORM bypass by normal roles, tax eligibility, immutable approval evidence, real cash matching and data completeness.
- Existing Grant Viewer, Manager and Approver and NGO Project Viewer and Funding Approver rights are unchanged. There is no dashboard, XLSX export, migration or new addon.

## 7. Verification

```bash
python3 scripts/ci/verify_ngo16_reconciliation.py docs/examples/ngo-16-reconciliation.csv
python3 -m unittest discover -s scripts/tests -p 'test_ngo16_reconciliation.py' -v
make reconciliation-check
```

The command exits 0 only when the schema, every source relationship and every expected measure match. Invalid input or an unreadable file exits 1 with a short message. CI and `make quality` run the sample and the tests.
