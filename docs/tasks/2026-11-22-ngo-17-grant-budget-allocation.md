# NGO-17 — Grant budget allocation

Baseline: 957a372, existing NGO-13 branch. Working branch: feat/ngo-17-grant-budget-allocation.

## Tasks

- Design: `docs/design/ngo-17-grant-budget-allocation.md`; review passed before code.
- Domain, ORM, immutable decisions and parent guards: implemented.
- Company/parent security and views: implemented.
- Workflow, real-user security and migration preflight tests: implemented; runtime suite passes.
- Required checks, daily log and independent final/security review: completed; findings fixed.

## Acceptance

Valid budgets approve; excess budgets fail; authorized category totals reconcile
within allocation and grant authority; controlled edits retain audit; currency and
company integrity hold; direct calls enforce the same roles as UI actions.

## Checks

Running container source verified: Odoo 20.0-20261015; Model.write(self, vals),
Model.unlink(self). Runtime tests and quality checks passed; see verification results below.


## Verification progress

- `make test TEST_DB=ngo_test_ngo17`: first failed on an incorrect view field placement,
  then exposed two new test expectation errors and an expense test expecting validation
  rather than the stronger category company access denial. Corrected all findings.
- `make test-update TEST_DB=ngo_test_ngo17`: passed, 227 tests, zero failures/errors.
- `make test TEST_DB=ngo_test_ngo17_fresh`: passed, 234 tests, zero failures/errors.
- `ruff check addons scripts`, `ruff format --check addons scripts`,
  `python3 scripts/validate_repo.py`, `git diff --check`: passed at this stage.
- `make devlog`: generated today's facts; narrative updated to actual results.
- Exact NGO-13 installation in ngo_test_ngo17_upgrade passed. Legacy seed initially
  exposed NGO-13's required related currency field; fixture supplies it explicitly.
- Generated-only ignored procurement bytecode from another checkout was preserved at
  /private/tmp/ngo17-preserved-procurement-bytecode, outside the addon scan.

## Changed surfaces

`addons/ngo_projects/domain/budget_rules.py`, `addons/ngo_projects/models/budget.py`,
`addons/ngo_projects/models/budget_event.py`, `addons/ngo_projects/models/allocation.py`,
`addons/ngo_projects/models/__init__.py`, `addons/ngo_projects/security/ir.access.csv`,
`addons/ngo_projects/views/budget_views.xml`, `addons/ngo_projects/views/allocation_views.xml`,
`addons/ngo_projects/tests/test_budget_line.py`, `addons/ngo_projects/tests/test_budget_rules.py`,
`addons/ngo_projects/tests/__init__.py`, `addons/ngo_projects/__manifest__.py`,
`addons/ngo_projects/migrations/20.0.1.2.0/pre-migrate.py`,
`addons/ngo_projects/migrations/20.0.1.2.0/post-migrate.py`,
`addons/ngo_expenses/tests/test_expense_request.py`, `scripts/check_ngo_budget_upgrade.py`,
`README.md`, `docs/architecture.md`.


## Final verification and review

- `make test TEST_DB=ngo_test_ngo17_final`: passed, 236 tests, zero failures/errors.
- `make test-update TEST_DB=ngo_test_ngo17_final`: passed, 234 tests, zero failures/errors.
- `make test-update TEST_DB=ngo_test_ngo17_upgrade`: passed, 232 tests,
  zero failures/errors; actual 20.0.1.1.0 → 20.0.1.2.0 pre/post migrations executed.
- Exact baseline install command:
  `docker compose run --rm -v /private/tmp/ngo17-baseline/addons:/mnt/extra-addons:ro odoo odoo -d ngo_test_ngo17_upgrade -i ngo_grants,ngo_projects,ngo_expenses --stop-after-init --without-demo`.
  Baseline source was extracted with git archive at 957a372; no other worktree was edited.
- Seed command:
  `docker compose run --rm -T -e NGO_BUDGET_UPGRADE_PHASE=seed -v /private/tmp/ngo17-baseline/addons:/mnt/extra-addons:ro odoo odoo shell -d ngo_test_ngo17_upgrade --no-http < scripts/check_ngo_budget_upgrade.py`.
- Verification command:
  `docker compose run --rm -T -e NGO_BUDGET_UPGRADE_PHASE=verify odoo odoo shell -d ngo_test_ngo17_upgrade --no-http < scripts/check_ngo_budget_upgrade.py`.
  Passed: business identities/amounts/states preserved; legacy hold and conservative
  totals enforced; parent withdrawal rejected; explicit review captured real evidence.
  Harness corrections supplied the baseline-required currency, used Odoo 20 config
  records instead of removed set_param/get_param methods, and normalized serialized
  relational tuples to JSON lists before comparison. These were fixture issues.
- `make quality`: passed (Ruff lint/format, repository validation, compileall, docs-check).
- `git diff --check`: passed.
- Independent final code/security review covered every changed/new file. Findings fixed:
  list-view atomic approval exposed; caller-hidden sibling regression added; trusted
  audit context defaults stripped and company supplied explicitly; stale task prose removed.
  No confirmed authorization or financial-capacity bypass remained in that review.
  The reviewer verified each fix and found no further actionable issue.

## Self-evaluation

Design reuses Odoo models and existing funding policy. Functionality is demonstrated
by workflow, ceiling and migration tests. Complexity stays within the current addon;
there is no new budget header, reservation or accounting service. Names and comments
explain authority and narrow privileged reads. Ruff verifies style; design, README,
architecture and daily log describe actual behavior. No coverage percentage is claimed.

## Limits and recovery

No browser interaction test or new independent-transaction budget race harness was
run; views were installed/validated by Odoo and the existing parent lock/revision
protocol is reused. Expenses retain their existing budget-neutral behavior. The
baseline category registry's broader identity issues remain outside this focused task.
No merge, persistent database upgrade or deployment was performed.
For production recovery restore matched pre-upgrade database and filestore with the
previous application version. See the design for legacy remediation and backup policy.


## Publication

The requester authorized commit, push and PR creation after implementation review.
The PR targets the existing NGO-13 branch to keep the review limited to NGO-17;
NGO-13 PR #62 remains its dependency. Retarget to main after that dependency merges.
The required Problem, Scope, Approach, Security/data, Tests, Risks and rollback,
and Reviewer notes sections include links to this task and today's daily log.
Merge is explicitly excluded from publication authorization.
