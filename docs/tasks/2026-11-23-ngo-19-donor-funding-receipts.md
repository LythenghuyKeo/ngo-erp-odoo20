# NGO-19 — Donor funding schedule and receipt tracking

Status: Implemented and verified. Issue #24. Epic EPIC-02.
Design note: `docs/design/ngo-19-donor-funding-receipts.md`.

## Scope and acceptance

- `addons/ngo_projects/models/funding_schedule.py`: `ngo.funding.schedule` planned installments;
  Grant-Manager-gated create/edit; cancel with a required reason that keeps the row; amount and
  agreement-term validation; `received_total` per installment.
- `addons/ngo_projects/models/funding_receipt.py`: `ngo.funding.receipt` actual receipts; immutable
  after recording; idempotent recording keyed on a trimmed, case-folded bank/external reference
  (identical retries return the existing receipt, conflicting reuse is rejected); blank references
  exempt; linked reversals that net both rows out of the received total; partial unique index over
  active received receipts created in `init()`; recording gated to non-draft grants.
- `addons/ngo_projects/models/grant.py`: `schedule_ids`/`receipt_ids` and computed
  `funding_expected_total`, `funding_received_total`, `funding_outstanding`, gated to grant viewers;
  values are informational and never raise spending authority.
- `addons/ngo_projects/domain/funding_rules.py` and `addons/ngo_projects/domain/__init__.py`:
  framework-independent amount validation and reference normalization / uniqueness keys.
- `addons/ngo_projects/security/ir.access.csv`: company and accessible-grant record-rule boundaries
  plus Grant Viewer read / Grant Manager cru rows for both models and the two reason wizards.
- `addons/ngo_projects/wizards/funding_wizards.py`, `addons/ngo_projects/wizards/__init__.py`,
  `addons/ngo_projects/__init__.py`: transient reason prompts delegating to the server actions.
- `addons/ngo_projects/views/funding_views.xml`: list/form views, menus, reversal/cancel wizard
  forms and a Donor Funding section on the grant form.
- `addons/ngo_projects/models/__init__.py`, `addons/ngo_projects/tests/__init__.py`,
  `addons/ngo_projects/__manifest__.py`: registrations, the new view file, version bump to
  `20.0.1.3.0`.
- `addons/ngo_projects/tests/test_funding_schedule.py`,
  `addons/ngo_projects/tests/test_funding_receipt.py`: behavior, idempotency, reversal, gating,
  permissions, company isolation and allocation budget-neutrality.

Acceptance (issue #24): expected and received records are distinguishable (separate models, separate
totals); duplicate-receipt retries are idempotent and conflicting reuse is rejected; receipt totals
are retrievable on the grant; recording raises no spending authority. All verified by tests.

## Decisions

Home addon is NGO Projects, not NGO Grants as the design note first proposed: `ngo.grant.company_id`
is defined only in NGO Projects (NGO-15), so company isolation (`company_id` related to the grant,
record rules, cross-company tests) is impossible at the NGO Grants layer. The requester approved the
move and keeping the recorder as Grant Manager (reusing `is_grant_manager`), since NGO Grants cannot
reference the NGO-15 Funding Approver group. Receipts are recordable only on non-draft grants;
schedules only once the grant carries its NGO-09 agreement reference and dates. Corrections use a
linked reversal entry that moves the original to Reversed; both are excluded from the received total.
Schedule and receipt rows are deliberately decoupled from the allocation/budget capacity protocol.

## Verification

- `make test TEST_DB=ngo_test_ngo19c` (fresh install, after review fixes): passed, 279 tests, zero
  failures/errors (ngo_projects 162).
- `make test-update TEST_DB=ngo_test_ngo19c` (upgrade): passed, 277 tests, zero failures/errors.
- `make quality`: passed (Ruff lint + format, `validate_repo.py`, `scripts/tests`, compileall, docs-check).
- `git diff --check`: clean.

Final review (`/code-review`) findings fixed: schedule form `grant_id` readonly once saved (matched
the model's immutability rule), `copy_data` guard added to the schedule (prevented double-counted
expected totals), server-side rejection of linking a receipt to a non-planned/foreign installment,
removal of the redundant single-column `reference_key` index, and added grant-viewer read tests.

Uniqueness is a partial unique index over active received receipts, so a reversed receipt's
reference may be recorded again (regression-tested). The schema change adds only new tables, with no
column changes to existing models, so no data migration is required. Upgrade is verified only in
disposable `ngo_test` databases. Rollback restores a matched database and filestore backup together
with the previous addon version if any funding schedule/receipt rows exist; dropping the new tables
while retaining such rows is unsupported. No persistent database upgrade or deployment was performed.

## Engineering and security assessment

Every public `action_*` and create/write path checks the Grant Manager role and record access on the
server; derived, state, reference-key, reversal and audit fields are rejected from client create and
write, and no context key is trusted as a bypass. Reversal counter-entries are created through a
narrow internal path that bypasses only the public create/write guards, never the ORM ACL, and uses
no `sudo()`. The one raw statement is the partial unique index DDL in `init()`, documented inline,
with no user-supplied values interpolated. Company isolation uses global record rules plus the
accessible-grant boundary and is tested cross-company. Existing allocation, budget and expense
suites remain green, confirming funding receipts do not alter spending capacity.
