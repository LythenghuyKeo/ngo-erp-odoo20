# NGO-19 — Donor funding schedule and receipt tracking

Status: Proposed design (reviewed before code). Issue #24. Epic EPIC-02.
Baseline: branch `codex/ngo-18-expense-submission`. Dependencies NGO-09 (grant agreement
reference and dates) and NGO-15 (funding permissions). Platform Odoo 20 / PostgreSQL.

## Objective and scope

Track a donor's *planned* installments separately from *actual* receipts against a grant,
so expected funding is never mistaken for cash in hand. Record bank/external references,
make duplicate references safe to retry, define a reversal policy for corrections, and
expose receipt totals. Recording a receipt must not raise any spending authority: schedule
and receipt rows stay fully decoupled from the NGO-17 allocation/budget capacity protocol
(`ngo.funding.policy` locks, allocation ceilings, reservation). Out of scope: bank-feed
integration, final approval/reservation, FX conversion and accounting posting.

Home addon: NGO Grants. Donor (`res.partner` donor fields) and the grant (`ngo.grant`)
already live there with `Monetary`/`currency_id`, so schedule and receipt are donor-side
records beside them. NGO Projects owns spending capacity and is intentionally not touched.

## Model design

Two new persistent models in NGO Grants.

Expected installment — `ngo.funding.schedule`:
- `grant_id` Many2one to `ngo.grant`, required, `ondelete="cascade"` (a planned installment
  has no meaning without its grant); `company_id` and `currency_id` related to the grant and
  stored, so company/currency cannot diverge from the grant.
- `amount` Monetary in the grant currency, strictly positive; `due_date` Date, required.
- `label`/`sequence` for ordering; `state` in `planned` / `cancelled`, default `planned`,
  readonly, workflow-managed. Cancellation requires a non-blank reason and keeps the row.
- Expected rows are a plan, never cash: they contribute only to the expected total.

Actual receipt — `ngo.funding.receipt`:
- `grant_id` Many2one to `ngo.grant`, required, `ondelete="restrict"` (received history is
  retained); `company_id`/`currency_id` related-stored to the grant as above.
- `amount` Monetary in the grant currency, strictly positive; `receipt_date` Date, required.
- `external_reference` Char, normalized (trimmed, case-folded), the idempotency key.
- `schedule_id` Many2one to `ngo.funding.schedule`, optional, same grant (constrained), to
  attribute a receipt to a planned installment; many receipts may fulfil one installment.
- `state` in `received` / `reversed`, default `received`, readonly, workflow-managed.
- `reversal_of_id` self Many2one (optional) linking a reversal entry to the receipt it voids.

Totals (retrievable, read-only, never cash authority):
- On `ngo.grant`: `funding_expected_total` (sum of `planned` schedule amounts),
  `funding_received_total` (sum of `received`, non-reversed receipts), and
  `funding_outstanding` (= grant `amount` − received, floored at zero), all `Monetary` in the
  grant currency via `read_group`-friendly computes. These are informational and explicitly
  do not feed allocation ceilings or expense availability.

## Policy

Expected vs received are distinct records and never co-mingle: a schedule row is a promise,
a receipt row is money arrived. Recording a receipt leaves budgets, allocations and expense
availability unchanged (budget-neutrality holds, as for NGO-18 expenses).

Duplicate handling (safe to retry): a database unique constraint on
`(company_id, grant_id, normalized external_reference)` prevents two receipts sharing a
reference within a grant. Recording is idempotent — re-submitting the same reference with the
same grant, amount, currency and date returns the existing receipt as success (safe retry),
while reusing the reference with different data raises `ValidationError`. A blank reference is
allowed and exempt from the uniqueness rule (manual entries without a bank reference).

Reversal policy: a posted receipt is immutable; it is not edited or deleted. A correction
posts a linked reversal that moves the original to `reversed` and excludes both from the
received total, preserving the full audit trail. Reversed originals and their reversals keep
their references and rows. Only a never-posted row (none exist, since receipts post on create)
could be deleted; copies are rejected (`copy=False` on reference/state/audit).

Grant state gating (decision, see Open decisions): schedule rows may be planned once the
grant carries its NGO-09 agreement reference and dates; receipts may be recorded only against
a non-draft grant (`submitted`/`active`/`closed`). Recording never changes the grant state.

Currency: receipts and schedule use the grant currency only; a mismatched currency is
rejected. No mixed-currency sums and no FX (AGENTS.md money rule).

## Authorization and mutation paths

Least privilege, reusing existing roles where they already fit. Recommended:
- Grant Manager (`ngo_grants.group_grant_manager`) maintains schedule rows and records and
  reverses receipts — Grant Manager already owns the grant/donor relationship. Reuse the
  existing `is_grant_manager`/`_check_manager_access` helper (single source of truth); do not
  inline a second group literal.
- A company-scoped read for funding/finance readers so totals and history are visible without
  write authority. No `base.group_user` CRUD.

Explicit `ir.access.csv` rows for both new models (header
`id,name,model_id,group_id/id,operation,domain`, operation strings such as `r`, `cru`). Every
public `action_*` (record receipt, reverse, cancel schedule) checks the role and record access
on the server — the UI is not the boundary; no context key is trusted as a bypass. State,
derived totals and audit fields are protected in create/write/defaults. Multi-company: company
consistency `@api.constrains` plus record rules; cross-company access is tested. No new raw SQL
is required (the NGO-17 capacity lock protocol is deliberately not involved, since receipts
grant no spending authority); the DB unique index is declared via `_sql_constraints` or a
pre-migration that reports conflicting IDs before adding the index. Odoo owns the transaction;
no `commit()` in model methods.

## Upgrade and recovery

Bump NGO Grants to `20.0.1.4.0`. New tables only; no change to existing grant/donor columns
or data. A pre-migration (if the unique index is added by migration) refuses pre-existing
duplicate references rather than silently rewriting data, reporting IDs only. Fresh install
and upgrade are verified only in disposable `ngo_test` databases. Any production upgrade needs
a matched database+filestore backup and explicit authorization; recovery restores that matched
backup and the previous addon version (manual table drops are not rollback).

## Verification

Tests (TransactionCase, real non-admin users via `new_test_user`): expected and received rows
are distinguishable and totalled independently; a duplicate-reference retry with identical data
is idempotent and a conflicting reuse is rejected; blank references bypass uniqueness; a
reversal nets both rows out of the received total and preserves audit; receipt/schedule
currency must equal the grant currency; schedule and receipt leave allocation/budget capacity
unchanged (budget-neutrality regression alongside the NGO-17/NGO-18 suites); grant-state gating
is enforced; manager-only recording/reversal is enforced and non-managers are denied on direct
`action_*` calls (not just hidden UI); cross-company recording is denied; defaults and direct
writes cannot set state/audit/derived fields. Place files as `test_funding_schedule.py` and
`test_funding_receipt.py` under `addons/ngo_grants/tests/`, each registered in
`tests/__init__.py`; shared fixtures in `tests/common.py`.

Gates: `make quality`, fresh `make test` and `make test-update`, `make devlog`,
`make docs-check`, `git diff --check`. Verify Odoo 20 APIs against the running pinned container
source before implementation.

## Open decisions (confirm before implementation)

1. Receipt recorder role: reuse Grant Manager (recommended) or introduce a dedicated
   Finance/Funding role? NGO-15 funding permissions may already define a suitable group.
2. Grant-state gating for receipts: non-draft only (recommended) vs active-only vs no gate.
3. Reversal representation: linked reversal entry + `reversed` state (recommended) vs a plain
   `reversed` flag without a counter-entry.
4. Whether `funding_outstanding` and the totals belong on `ngo.grant` (recommended) or a
   separate read-only summary, given they must never be mistaken for spending authority.
