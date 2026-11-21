# NGO-16 — Financial Reporting Data Contract

Issue: [#21](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/21). Baseline: 8a02844.
Policy decisions confirmed by the requester on 2026-11-21.

## 1. Delivery boundary

This contract, fictional source-linked CSV worksheet, standard-library Decimal validator and
regression tests implement NGO-16's documentation/reconciliation scope. They are not an Odoo
report, export, accounting adapter, approval workflow or authorization mechanism. No database
connection or business-record mutation is performed. A successful worksheet check proves its
declared arithmetic and relationships, not the authenticity/completeness of accounting data.

NGO-04 is a merged proposal, NGO-12 a merged category specification. Category/budget/expense
implementations and NGO-15 procurement are unmerged dependencies. Existing grants, projects,
allocations and allocation events are implemented. Missing operational sources below must
remain unavailable, never substituted with zero in a future report.

The original audit is preserved as a dated pre-implementation observation in
[the audit record](../tasks/2026-11-21-ngo-16-independent-verification.md).

## 2. Approved financial policies

- A worksheet contains one company and its currency, with explicit currency decimal places.
  Every parent/child must agree. No FX or cross-company/currency grand total is supported.
  Separate files may describe different companies/currencies; they must never be summed.
- Reporting is current state at a declared extraction date. `as_of` must equal `extracted_on`;
  historical reconstruction is rejected. An archived fictional worksheet is an immutable
  example of a declared snapshot, not proof Odoo can reconstruct past balances.
- Actual includes only posted vendor expense lines and their explicitly linked posted credits
  or reversals. Include the documented nonrecoverable tax charged to an approved expense
  account and attributed to the same budget line. Exclude recoverable VAT, manual journals,
  stock valuation and FX. The source tax breakdown is required; no tax-rate inference.
- Commitments use the same eligible cost basis: net cost plus documented nonrecoverable tax.
  Only posted attributed bills/credits convert commitments. Native `qty_invoiced` is not the
  source because it includes draft bills in pinned Odoo 20.
- Partial releases are retained amounts. Final release or cancellation is an explicit approved
  closure: open commitment stays zero after subsequent credits. Actual still decreases.
- Paid is attributed vendor cash settlement, including partial payments and gross cash tax
  components; cash refunds reduce Paid. Credit offsets, write-offs, transfers and FX are not
  cash. Received is attributed donor cash at grant level, reduced by donor cash refunds.
  Neither Paid nor Received changes expenditure or Available; receipts do not cap spending.
- Full eligible overbilling is Actual. Report negative availability and overbilling; never
  clamp Actual or Available to zero. This read-only tool does not block accounting posting.
- Awards/allocations/budgets/releases need approval reference, date, actor and declared role.
  Grant Approver approves awards; Funding Approver approves allocations, budgets and releases.
  Unverified legacy awards are excluded; approved closed grants remain in financial totals.
  A writable state alone is insufficient evidence. CSV role declarations are not real user
  authorization; future extraction must verify immutable evidence under normal Odoo access.

These choices supersede conflicting NGO-04 recommendations for this limited contract. They
do not change the older specification or unmerged addons' behavior.

## 3. Authoritative sources and eligibility

| Measure | Source and stable relationship | Eligibility/company/currency/cutoff |
|---|---|---|
| Approved award | Implemented ngo.grant.amount, currency_id, company_id, approved_on/by | Verified approval; Active or Closed; explicit company; no legacy provenance inference |
| Approved allocation | Implemented ngo.project.grant.allocation.amount and decision event | Current Approved; grant/project pair, common company currency, approval evidence and eligibility window |
| Approved budget | Future category budget on allocation, not project ngo_budget_amount | Approved amount and auditable Funding Approver evidence; category ID and allocation/project link; unmerged state field alone insufficient |
| Open commitment | Future projection of approved purchase.order.line and approved release/closure decisions | Confirmed Purchase or cancelled-with-closure; explicit budget line; eligible cost basis; posted-only bill attributions |
| Actual | account.move.line with move_id.state=posted, move type in_invoice/in_refund or linked reversal | Approved expense account, explicit single budget attribution, signed credit/reversal, accounting date <= extraction; source company/currency match |
| Paid | Explicit cash attribution supported by account.partial.reconcile and its cash/payment journal source | Posted cash settlement of original posted bill; no noncash offsets; separate unique source attribution; refund source retained |
| Received | Explicit grant/donor attribution of account.payment and its posted cash evidence | Inbound donor cash/refund; grant-level only; never repeat per project/category |
| Available | Approved budget minus eligible Actual minus open commitments | Same company/currency and current extraction cutoff for all terms |

Pinned native source inspected during the audit: Odoo 20.0-20261015, revision
49529f034a60e4e9838e08e0a5616e5f2f38c601. Account/Purchase source is shipped but not installed
by this branch's baseline addons. No NGO accounting attribution exists yet. Native move states
are draft/posted/cancel; purchase states draft/sent/to approve/purchase/cancel. Payment status
alone is not proof of cash or grant attribution.

Grant/project/category IDs, not mutable labels, identify dimensions. Category identity must
remain company-scoped and archived categories remain reportable. No category ledger is added
here. Future model ownership must be reconciled: NGO-12 proposes NGO Grants, while unmerged
category/budget code sits in NGO Projects; actual allocations belong to NGO Projects.

## 4. Equations and correction semantics

For commitment K, all values in company currency:

```text
C = approved net PO cost + nonrecoverable tax
B = eligible posted attributed bills - linked posted credits/reversals
R = approved partial release amounts
Open(K) = 0 if final closure exists, otherwise max(0, C - B - R)
Overbilled(K) = max(0, B - C)
Actual(L) = sum(eligible posted bill costs) - sum(linked posted credit/reversal costs)
Available(L) = ApprovedBudget(L) - Actual(L) - sum(Open(K) linked to L)
Paid(L) = attributed gross cash settlements of L's bills - linked cash refunds
Received(G) = donor cash receipts attributed to G - linked donor cash refunds
```

Paid includes explicitly attributed cash for `eligible=no` bills too: cash actually moved even
when the cost is excluded from Actual. Net settlements after linked refunds cannot exceed the
original gross bill; repayments after refunds are supported. Cumulative partial releases cannot
exceed approved C and cannot follow final closure. Later bills may still exceed C minus prior
releases: report the actual cost rather than retroactively invalidating an earlier release.

Grant totals sum each budget's Budget/Open/Actual/Paid/Available/Overbilled once. Award and
Allocation are separate ceilings, not expenditure or income; Received appears once per grant.
Allocation totals cannot exceed Award and approved budget totals cannot exceed their allocation.
Duplicate source lines and split attribution of one source row are rejected in v1. Split funding
needs a separately verified allocation ledger with source-level conservation before support.

Credits and reversals reference an original posted bill, inherit its budget and commitment,
and cannot cumulatively credit more than that bill's net/nonrecoverable/recoverable components.
An explicit reversal reverses the entire bill and cannot coexist with prior posted credits.
Draft/cancelled bills and corrections contribute zero, not a negative cost. Cash refunds link
their original cash event and cannot cumulatively exceed it. Cash can exceed remaining Actual
after a credit while the refund is still unpaid: this is not another expenditure.

Bill costs and commitments must fall within the allocation's inclusive eligibility window;
the allocation window is within its grant. Corrections/refunds may occur after that window,
but not before the original or after extraction. Future-dated snapshot facts are rejected,
not silently omitted. No period-start filter is applied to Available: it is cumulative capacity.
Historical posting-state changes and late/backdated corrections require archived snapshots or
an effective-dated ledger in a future change.

Reporting consumers must require company/currency and extraction date. Optional grant,
project and category selectors use stable relational IDs and select budget facts through
their allocation. Recompute selected-budget totals; label them as selected-scope totals.
Award/allocation ceilings and grant receipts remain explicitly whole-grant measures, never
proportioned or repeated into category/project totals. An optional period activity view may
filter accounting/cash dates inclusively, but must not relabel that activity as cumulative
Available or imply historical commitments. The v1 validator validates the complete declared
snapshot and its expectations; it has no filter or historical report command.

## 5. Worksheet schema v1

The CSV uses an exact header, one record per row, explicit decimal strings and ISO dates.
Unknown/missing/duplicate columns, blank records, unused populated fields, invalid references,
duplicate IDs/source keys, nonfinite amounts and excess decimal precision are errors. Amounts
are nonnegative magnitudes; kind determines the credit/refund sign. Expected Actual/Available
may be signed. Currency precision is declared company metadata, not an FX conversion setting.
All declared monetary fields are already rounded source amounts; the validator never rounds
an invalid value into acceptance. No binary float or arithmetic tolerance is used.

Common fields: record_type, id, parent_id, reference_id, commitment_id, source_id, company,
currency, places, as_of, extracted_on, mode, project, category, state, date, start, end,
approval_ref, approval_actor, approval_role, approved_on, eligible, move_type, account_id,
account_kind, eligibility_ref, tax_ref, amount,
nonrecoverable_tax, recoverable_tax, expected_award, expected_allocation, expected_budget,
expected_open, expected_actual, expected_paid, expected_received, expected_available,
expected_overbilled.

| record_type | Parent / reference | State and other fields |
|---|---|---|
| grant | None | active/closed; approval; grant eligibility start/end; amount; source ngo.grant |
| allocation | Grant | approved; Funding Approver evidence; project; start/end; amount; source allocation |
| budget | Allocation | approved; Funding Approver evidence; category; amount; source future budget line |
| commitment | Budget | purchase/cancel; date; amount + tax breakdown; source purchase.order.line |
| bill | Budget; optional commitment_id | draft/posted/cancel; date; eligible yes/no; amount + tax breakdown; source account.move.line |
| credit / reversal | Budget; reference_id = original bill | draft/posted/cancel; date; same eligible classification; amount + tax breakdown; source account.move.line |
| release | Commitment | approved; date; Funding Approver evidence; amount; source ngo.release |
| closure | Commitment | released/cancelled; date; Funding Approver evidence; amount=0; source ngo.closure |
| payment | Original posted bill | posted; date; amount; source cash.settlement (verified cash attribution unit) |
| payment_refund | Original payment | posted; date; amount; source cash.refund |
| receipt | Grant | posted; date; amount; source donor.receipt (verified grant cash attribution unit) |
| receipt_refund | Original receipt | posted; date; amount; source donor.refund |
| expected_budget | Budget | All six budget measures required: Budget/Open/Actual/Paid/Available/Overbilled; no source fields |
| expected_grant | Grant | All nine expected measures required, including Award/Allocation/Received; no source fields |

Common metadata company/currency/places/as_of/extracted_on/mode=current is required on every
row and must agree. IDs/source IDs are stable nonblank identifiers. Source IDs use model:id
namespaces listed above (allocation namespace ngo.project.grant.allocation; budget ngo.budget.line).
Source identifiers have a positive integer suffix; alternate split suffixes are rejected.
Bill/credit/reversal rows require move_type, account_id, account_kind (expense/other), and
eligibility_ref. An eligible cost must declare an approved expense account. Bills must be
in_invoice; credits in_refund; an explicit linked reversal may be in_refund or entry, while
unlinked manual entries remain unsupported. Corrections inherit the original account and
eligibility evidence. A positive nonrecoverable_tax requires a nonblank tax_ref to its reviewed
source breakdown; zero nonrecoverable_tax requires blank tax_ref. These references declare
evidence, they cannot authenticate an approval or inspect tax/account setup.

Approval date is required instead of `date` for approved ceilings; partial/final releases have
both effective date and approval date. A parent approval cannot follow a child cost/approval.
Receipt dates cannot precede grant approval. The actual approval actor identity/role/source
authenticity must be verified by a future trusted extractor; arbitrary CSV text proves none.

Expected rows are an independent oracle: exactly one per budget and grant. Missing, extra,
duplicated or incorrect expectations fail. No expectations are generated by the validator.
The sample contains independent literal totals; tests also assert hand-calculated scenarios.

### Fictional sample reconciliation

| Budget | Approved | Open | Actual | Paid | Available | Overbilled |
|---|---:|---:|---:|---:|---:|---:|
| B1: taxed partial billing, credit and partial release | 600 | 200 | 88 | 45 | 312 | 0 |
| B2: overbilling and partial credit | 200 | 0 | 240 | 0 | -40 | 40 |
| B3: final release then credit, direct bill/reversal, excluded cost cash | 300 | 0 | 40 | 40 | 260 | 0 |
| B4: zero budget, cancelled PO with retained posted bill | 0 | 0 | 10 | 3 | -10 | 0 |

G1: Award 2,000; Allocation 1,500; Budget 1,100; Open 200; Actual 368; Paid 85;
Received 650 (700 less 50 refund); Available 532; Overbilled 40.
G2 is an approved closed grant: Award 500; Allocation 400; Budget 0; Open 0; Actual 10;
Paid 3; Received 100; Available -10; Overbilled 0. These are separate grant expectations,
not a combined income/award/receipt total. Tax and cash assumptions are explicit in each source row.

## 6. Security and operational limitations

The validator reads a local file only; no ORM, SQL, sudo, write, network, export or account reset.
Company/reference/currency checks prevent inconsistent worksheet relationships, not access
to files a caller already possesses. No PII is needed in samples; CLI errors identify rows/rules
without echoing arbitrary source text or amounts. Future report extraction must honor the
requesting user's companies, source ACLs and parent access; fail on unavailable sources rather
than produce misleading partial financial totals. No broadly readable sudo-derived fields.

Normal-role direct ORM bypass, source tax eligibility, immutable approval provenance, real cash
matching and data completeness require future Odoo integration/security tests. This standalone
change neither implements nor certifies them. Existing Grant Viewer/Manager/Approver and NGO
Project Viewer/Funding Approver rights remain unchanged. No dashboard, XLSX, migration or new addon.

## 7. Verification and use

```bash
python3 scripts/verify_ngo16_reconciliation.py docs/examples/ngo-16-reconciliation.csv
python3 -m unittest discover -s scripts/tests -p 'test_ngo16_reconciliation.py' -v
make reconciliation-check
```

CLI returns 0 only when the schema, all source relationships and every expected measure match;
invalid input or file access returns 1 with a concise diagnostic. CI and `make quality` run the
sample and regression suite. Actual results and limitations belong in the implementation task
record, not inferred from this contract.
