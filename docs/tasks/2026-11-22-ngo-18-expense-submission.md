# NGO-18 — Expense submission validation

Status: Implemented and verified. Issue #23.

## Scope and acceptance

- `addons/ngo_expenses/models/expense_request.py`: requester-only atomic Draft to Submitted
  action; revalidate mandatory data and funding eligibility; block direct state writes.
- `addons/ngo_expenses/views/expense_views.xml`: Submit button and submitted readonly fields.
- `addons/ngo_expenses/models/grant.py` and `addons/ngo_expenses/models/allocation.py`:
  retain existing funding safeguards for submitted requests.
- `addons/ngo_expenses/tests/test_expense_submission.py`: valid grant-only/project-linked,
  invalid/repeated/batch/unauthorized/company submissions and unchanged funding totals.
- `addons/ngo_expenses/__manifest__.py`: upgrade version; no new columns or data migration.

## Decisions

Only the original requester with the Expense Requester role may submit. Managers cannot
submit another user's request. Archived categories/projects reject submission; project
activation remains deferred. Approved category budgets are not required. Submission does
not approve, reserve or consume funds. Submitted records retain existing funding guards.

## Verification

- `make test-update TEST_DB=ngo_test_ngo18_final`: passed, 249 tests, zero failures/errors.
- `make quality`: passed (Ruff, formatting, validation, compilation, documentation checks).
- `git diff --check`: passed.
- `make test TEST_DB=ngo_test_ngo18_verified`: passed, 251 tests, zero failures/errors.
- Independent code/security review completed; actionable findings fixed.

The submission test is registered in `addons/ngo_expenses/tests/__init__.py`.
The version adds a selection value, with no new columns or historical state changes.
Upgrade is verified only in disposable test data. To roll back, restore database and
filestore together with the previous addon version if any Submitted records exist;
removing the new state while retaining such records is unsupported.

Updated the expected guard message in
`addons/ngo_expenses/tests/test_expense_funding_guards.py` for the expanded state scope.
Initial test execution found that stale message expectation and a category archive test
using the wrong actor. A second run found the budget snapshot reader lacked funding
field permissions; it now reads as the existing Project Manager fixture. Final fresh
and upgrade runs passed after these corrections.

Review identified a context `default_state` bypass; creation now explicitly sets Draft,
with a copy/default regression test. Submitted requests have no resolution action in
this issue; their funding guards remain until the later workflow is implemented.
No persistent database upgrade or deployment was performed. The requester authorized
committing, pushing and opening a PR, without merging. Publication targets
feat/ngo-17-grant-budget-allocation (open dependency PR #66) for a focused NGO-18 diff.


## Engineering and OCA assessment

The change preserves Odoo-native ORM permissions and existing company/ownership
boundaries. Public submission checks role, record access and requester identity;
state defaults cannot bypass the action. All batch validation precedes the state
write inside a savepoint. Funding locks and category archival locks follow existing
protocols; no new privileged reads or SQL business writes are introduced.

OCA conventions: Partial (applicable repository conventions satisfied; no claim
of external OCA certification). No pre-commit or pylint-odoo configuration was found;
those checks were not enabled or run. Browser interaction and a new independent
transaction race harness were not run. Runtime view installation and workflow,
permission, batch, legacy-invalid-data and budget-neutrality tests provide the
executed evidence. Final approval/reservation and submitted resolution are deferred.

`docs/architecture.md` documents the submission boundary; `README.md` describes usage.


## CI documentation correction

The first PR run failed before Odoo installation: the same-day generated log includes
NGO-17 entries inherited from the dependency branch. Local checks against main did
not reproduce the narrower PR-base comparison. Reproduced with
`python3 scripts/check_docs.py --base origin/feat/ngo-17-grant-budget-allocation`.

`scripts/check_docs.py` now permits generated paths already documented in the merge
base, while new paths must still belong to the actual diff. It preserves the shared
daily history without removing documentation safeguards. Added real disposable Git
history regressions in `scripts/tests/test_check_docs.py`: inherited paths succeed,
new unrelated paths fail, a new daily log cannot inherit another log's paths, and
undocumented code fails. `Makefile` and `.github/workflows/ci-cd.yml` run these tests.

`python3 -m unittest discover -s scripts/tests -v`: passed, four tests.
Application code is unchanged; earlier Odoo results remain the implementation evidence.
Final CI-base quality checks and independent review are recorded in the daily log.
