# NGO-09 — Grant agreement details

Issue: [#14](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/14).

## Scope and confirmed requirements

Reuse existing `amount`, `currency_id`, `start_date` and `end_date` for the award.
Add agreement reference, plain-text funding terms and reporting frequency.
The requester confirmed reference and both dates are required before activation;
incomplete drafts and existing grants must remain usable. Viewers read/download
documents; Managers upload, replace and remove them. No payments, amendments,
new workflow states, company schema or company record rules are included.

## Assignment and acceptance record

| Task | Owner | Files / evidence | Status |
|---|---|---|---|
| Verify current main, NGO-05 and Odoo attachment APIs | Main agent / Explorer | Existing grant/donor source, running `ir.attachment` implementation and access domains | Complete |
| Add agreement validation and document UI | Main agent / Implementer | Grant/domain/attachment extensions, manifest and grant/document views | Complete |
| Cover happy path, invalid input, direct bypass and roles | Main agent / Implementer | Registered TransactionCase and pure-domain tests | Complete |
| Prove upgrade preserves grants and document bytes/links | Main agent / Implementer | Seeded baseline updated successfully; IDs/fields/states/bytes/links and download privacy verified | Complete |
| Quality checks, generated log and final review | Main agent + review agent | Pinned quality checks pass; review findings fixed and verified | Complete |

## Implementation contract

Grant Managers keep existing edit rights; other roles receive no new grant write
access. Reference and dates are checked whenever a record enters active, including
direct create/write, without forcing missing values onto legacy active/closed
records during upgrade or unrelated edits. New columns are nullable and have no
invented reference or reporting-frequency defaults.

Documents use native `ir.attachment` binary storage, linked directly by
`res_model='ngo.grant'` and `res_id`. Dedicated document list/form views are opened
from a grant action that checks read access. Native attachment parent-write checks
authorize create/update/delete. The narrow attachment extension keeps grant
documents private and bound to a saved grant; a document cannot be moved to
another record or made public/token-shared through direct writes. Removal uses
authorized deletion. A global read guard plus a narrow download override also
protect legacy documents still carrying old public/token metadata. The download
override's justified `sudo()` inspects only the resource model before enforcing
normal read access. No broad attachment CRUD or mail dependency is added.
Attachments unrelated to grants retain native behavior.

## Changed files

- `addons/ngo_grants/domain/grant_rules.py`: pure activation completeness and finite,
  positive award validation; existing inclusive date rule retained.
- `addons/ngo_grants/models/grant.py`: nullable agreement fields, normalized reference,
  direct activation validation, authorized document action and count.
- `addons/ngo_grants/models/ir_attachment.py` and `addons/ngo_grants/models/__init__.py`:
  native attachment extension; private binary files, immutable parent link and
  grant authorization on public/token download paths.
- `addons/ngo_grants/security/ir.access.csv`: grant-document read restriction,
  composed with native attachment permissions; no new grant roles or write rights.
- `addons/ngo_grants/views/grant_views.xml` and
  `addons/ngo_grants/views/agreement_document_views.xml`: grant terms, Documents
  button, editable manager and read-only viewer document views.
- `addons/ngo_grants/tests/test_grant_agreement.py` and
  `addons/ngo_grants/tests/__init__.py`: 19 registered agreement/document tests.
- `addons/ngo_grants/tests/test_donor.py`, `addons/ngo_grants/tests/test_grant.py` and
  `addons/ngo_grants/tests/test_grant_permissions.py`: activation fixtures now include
  agreement reference/dates; permission snapshots include the new terms.
- `addons/ngo_grants/__manifest__.py`: version 20.0.1.2.0 and document view registration.
- `scripts/check_grant_agreement_upgrade.py`: repeatable disposable legacy seed and
  post-upgrade assertions, refusing non-test databases.
- `README.md` and `docs/architecture.md`: user instructions and actual security/data behavior.

## Validation and migration

New columns have no required database constraint or invented defaults. Existing
IDs, donors, amounts, currencies, dates, states and attachment references are
retained; no data backfill is required. The update does not revalidate unchanged
legacy active/closed rows. New/transitioning active rows need reference and dates.
Only disposable test databases were installed/upgraded. No persistent database
migration is authorized by this task.

Local test commands used the original Compose project/environment and read-only
addon mounts into one-off containers. Override files are temporary, not credentials:

```bash
NGO09_PROJECT=/Users/bp-keo/Downloads/odoo20-ngo-starter
NGO09_COMPOSE="docker compose --project-directory $NGO09_PROJECT -f $NGO09_PROJECT/compose.yaml -f /private/tmp/ngo09-compose.yaml"
NGO09_BASELINE_COMPOSE="docker compose --project-directory $NGO09_PROJECT -f $NGO09_PROJECT/compose.yaml -f /private/tmp/ngo09-baseline-compose.yaml"
```

The overrides mount this checkout's addons or a clean pre-change baseline at
`/mnt/extra-addons`. The existing Odoo service and persistent databases are unchanged.

- `make test TEST_DB=ngo_test_ngo09_upgrade COMPOSE="$NGO09_BASELINE_COMPOSE"` — passed
  on the pre-change baseline; 0 failed, 0 errors.
- Baseline `odoo shell -d ngo_test_ngo09_upgrade --no-http` fixture seed — passed.
  Created three incomplete legacy states and private/public/token document fixtures.
- `make test TEST_DB=ngo_test_ngo09_final COMPOSE="$NGO09_COMPOSE"` — passed; Odoo
  reported 0 failed, 0 errors of 63 tests, including existing donor/workflow/role tests.
- `make test-update TEST_DB=ngo_test_ngo09_upgrade COMPOSE="$NGO09_COMPOSE"` — passed;
  Odoo reported 0 failed, 0 errors of 61 tests.
- Post-upgrade `odoo shell -d ngo_test_ngo09_upgrade --no-http` assertions — passed:
  original IDs/data/links/checksums and binary contents preserved, legacy active
  grant editable, incomplete draft activation rejected, no-role downloads denied
  even with legacy public/token metadata.
- `$NGO09_COMPOSE run --rm -T -e NGO_UPGRADE_PHASE=verify odoo odoo shell -d ngo_test_ngo09_upgrade --no-http < scripts/check_grant_agreement_upgrade.py`
  — passed with the committed reproducible helper.
- Initial fresh suite exposed validation opening file contents before Odoo writes
  them after create. Changed the check to server-computed file size; subsequent
  fresh and upgrade suites pass. The test helper now opens Odoo 20 BinaryFile values.
- The first temporary baseline seed used an unavailable `set_param` helper; no
  fixture transaction was committed. Replaced it with native ORM create and seeded
  successfully. The committed helper uses the verified Odoo 20 API.
- Full rehearsal with the committed helper — passed: baseline
  `make test TEST_DB=ngo_test_ngo09_rehearsal COMPOSE="$NGO09_BASELINE_COMPOSE"`,
  helper `NGO_UPGRADE_PHASE=seed`,
  `make test-update TEST_DB=ngo_test_ngo09_rehearsal COMPOSE="$NGO09_COMPOSE"`,
  and helper `NGO_UPGRADE_PHASE=verify`. Upgrade suite: 0 failed, 0 errors of 61 tests;
  post-upgrade assertions passed. The public-download regression also verifies
  unrelated attachments retain native behavior.
- `make quality RUFF=/tmp/ngo06-uv-cache/archive-v0/lhQKlhW3w7tcmQzR28dLc/bin/ruff`
  — passed (lint, format check, repository validation, compileall and docs-check).
  A final added test assertion initially needed formatting; formatted it and reran successfully.
- `make devlog`, `make docs-check` and `git diff --check` — passed.
- Independent code/security review found a direct `db_datas` write could bypass
  content validation for database-backed attachments. Reproduced with a failing
  Odoo regression (`ValidationError not raised`). Grant document writes now reject
  direct storage-column updates for both current and incoming grant bindings;
  normal file replacements use `raw`, preserving native size/checksum maintenance.
  Regression covers empty/nonempty storage writes, valid replacement, and combined
  rebind/storage mutation with original data unchanged after rejection.
- Separated sharing/link validation from file-content validation so Managers can
  replace legacy public/token scans without editing hidden metadata. Legacy flags
  remain, while read/download authorization still makes access private.
  The upgrade helper verifies replacement of each legacy file and unchanged links.
- After the first review fix, fresh suite on `ngo_test_ngo09_review_final` passed
  with 0 failures/errors of 64 tests, and the extended helper passed. The final
  rebinding guard passed the full upgrade suite on `ngo_test_ngo09_rehearsal`
  (0 failures/errors of 62 tests). The reviewer verified the fix and reported
  no remaining actionable findings.
- `make test TEST_DB=ngo_test_ngo09_checked COMPOSE="$NGO09_COMPOSE"` — final fresh
  install passed with 0 failures/errors of 64 tests. Final document labels use
  File, Size (bytes) and Uploaded to avoid exposing storage terminology.
- `make test-update TEST_DB=ngo_test_ngo09_checked COMPOSE="$NGO09_COMPOSE"` — final
  update passed with 0 failures/errors of 62 tests, including the document forms.

To repeat the upgrade probe on another unused disposable database: install the
old addon, run the committed helper with `NGO_UPGRADE_PHASE=seed`, update the addon,
then run it with `NGO_UPGRADE_PHASE=verify`. The seed commits only its test fixtures;
verification rolls back temporary role/edit checks. No databases or volumes are deleted.

## Risks and rollback

Grant company isolation is still absent in the baseline and is not claimed here.
Rollback after an authorized persistent upgrade requires matching database and
filestore backup with compatible code; deleting the new fields loses their data.
