# NGO-06 — Grant workflow permission tests

Issue: [#11](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/11).

## Scope and acceptance criteria

Prove the existing grant authorization boundary through Odoo ORM calls with real
non-admin Viewer, Manager and internal no-role users. Preserve existing workflow
states, validation and production permissions.

| Task | Files | Acceptance evidence | Status |
|------|-------|---------------------|--------|
| Inspect framework and authorization | Existing grant model, security and tests | Verified running Odoo's user switching and exception helpers; reviewed current role ACLs | Complete |
| Add permission regression tests | `addons/ngo_grants/tests/test_grant_permissions.py`, `addons/ngo_grants/tests/__init__.py` | Explicit CRUD and direct action calls with each role; denied calls preserve grant data | Complete |
| Validate and document | This task record and daily log | Full addon suite and local quality checks | Complete |
| Final code and security review | All changed files | Independent reviewer found no actionable issues | Complete |

## Implementation

- New registered TransactionCase suite checks role membership and verifies user
  environments do not run in superuser mode.
- Viewers read draft, active and closed grants. Viewers and no-role users cannot
  create, edit, directly write state, activate or close grants. No-role users also
  cannot read a known record or search grants.
- All three roles are denied deletion in every state. Managers can create, read,
  edit, activate and close grants; all invalid singleton transitions remain rejected.
- Direct workflow calls cover all states and multiple-record recordsets.
- Denial assertions compare grant IDs and business fields before and after the
  operation, invalidating cached fields before the second read. They use the
  standard unittest exception assertion inside a savepoint because Odoo's own
  assertion would roll back before inspection and conceal partial mutations.

## Security and data

Production models, ACLs and views are unchanged. No new roles, permissions, sudo
operations or context authorization bypasses are introduced. Current grants have
no company field or company record rules; company isolation is not implemented or
claimed by this test-only change. Money is checked per record without aggregation.
Tests use an unused disposable database; no persistent database is upgraded or
deleted. No schema change or migration is required; rollback removes the added
test file and its registration.

## Validation

- `ruff format addons/ngo_grants/tests/test_grant_permissions.py` — passed.
- `ruff check addons/ngo_grants/tests/test_grant_permissions.py` — passed.
- `make test TEST_DB=ngo_test_ngo06_20261107` — passed, 0 failed and 0 errors;
  all ten new tests ran alongside the existing addon suite.
- `make quality` with host Ruff 0.15.11 — failed formatting an unchanged donor
  model; reran with the CI-pinned version instead of changing unrelated code.
- `make quality RUFF=/tmp/ngo06-uv-cache/archive-v0/lhQKlhW3w7tcmQzR28dLc/bin/ruff`
  — passed with Ruff 0.13.0 (lint, format check, validation, compileall and docs).
- `make docs-check` and `git diff --check` — passed.
- `make test-update` — not run; no schema or production code changes.
- Independent code/security review — complete; no actionable findings in the four
  changed files. Test registration, authorization coverage and docs were reviewed.
