# NGO-11: Project registry and grant allocations

Issue: https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/16

## Acceptance and assignment

Implement the requester's expanded allocation scope and phased project lifecycle
in `docs/design/ngo-11-project-registry.md` on main at
fae022ecdcf6c7bb1dc8b295d60d56daaba9c99a (merged NGO-10).

| Task | Owner | Acceptance | Status |
|---|---|---|---|
| Inspect native Project and permissions | Explorer | Source evidence and protected entry paths | Complete; actual pinned image verified in CI |
| Review phased design | Review agent | Concrete models, company migration, roles and locks | Complete; clarifications incorporated |
| Implement domain/models/security/views | Codex + explorer | Registry, allocations, company/parent guards | Complete; runtime validation passed |
| ORM/security/upgrade/concurrency tests | Test agent + Codex | Allowed and rejected cases in disposable DBs | Complete; install/update and all nine races passed |
| Documentation and final review | Codex + reviewer | Accurate checks, full review, no actionable findings | Complete; findings fixed and independently verified |

## Environment and authorization

The original checkout's uncommitted NGO-06 work is untouched. Implementation uses
an isolated shallow snapshot in /private/tmp/ngo11-projects; its exact tree and
signed baseline commit SHA were verified against GitHub. Local Docker remains
unavailable. The requester approved full allocations, deferred project activation,
legacy company assignment before linking, and separate funding authority with
self-approval for that role. No persistent database changes, merge or deployment
are authorized.

## Implementation and safety

The new addon uses native Project plus explicit allocation and immutable event
models. Company-null historical grants remain unchanged until manual assignment;
no historical funding or company ownership is invented. Server and global access
boundaries protect direct writes, contextual defaults, native task movement,
copy/templates and native administrator/portal combinations. Company and donor
mutations, analytic dependencies and company-currency changes cannot invalidate
retained funding. A shared parameterized lock/revision protocol serializes capacity
checks. Model methods never commit; only guarded disposable test harnesses commit
fixtures for upgrade and independent-cursor tests.

The requester explicitly expanded the issue to full allocations but deferred
project activation. Budget allocations are not expense approvals, commitments,
cash balances or spending authority. Later downstream addons must add obligation
checks before releasing used funding. No persistent install/upgrade was performed.
Before a separately authorized persistent rollout, back up database and filestore
together; rollback restores that pair with the compatible previous code, rather
than deleting allocations or reverting code alone.

## Local checks

- `make lint format-check validate RUFF=/private/tmp/ngo10-tools/bin/ruff` — passed
  with Ruff 0.13.0, XML/CSV/manifest/test registration validation and compileall.
- `make test TEST_DB=ngo_test_ngo11_fresh COMPOSE='docker compose --project-name ngo11-test --env-file /Users/bp-keo/Downloads/odoo20-ngo-starter/.env'`
  — blocked before install: local Docker daemon unavailable.
- `make test-update TEST_DB=ngo_test_ngo11_fresh COMPOSE='docker compose --project-name ngo11-test --env-file /Users/bp-keo/Downloads/odoo20-ngo-starter/.env'`
  — blocked before upgrade for the same reason.

CI now runs both NGO addons, actual-image source inspection, baseline registry seed,
new addon installation, ownership/history verification, both-addon update/tests,
and independent-transaction capacity races. The earlier attempts and final passing evidence are recorded below. Exact harnesses are `scripts/check_ngo_project_runtime.py`,
`scripts/check_ngo_project_upgrade.py` and `scripts/check_ngo_project_concurrency.py`.

## Review and first CI findings

Independent review identified first-link source identity races, native customer
merge, native portal/sharing authorization and group-side manager-membership paths.
The reviewer verified targeted code fixes for all four findings. Regression
coverage now includes effective native defaults and ordinary-to-NGO conversion,
with nine independent-transaction races. The final runtime outcome is recorded below.

[First CI run](https://github.com/LythenghuyKeo/ngo-erp-odoo20/actions/runs/42456244294)
installed both addons and ran the suite, reporting 0 failures and 7 errors. The
errors concerned test-role reads of restricted grant totals, native export-denial
exception type, native ordinary-copy reading a restricted extension field, and a
redundant native analytic-company inverse write. These failures are recorded as
failures; no runtime pass is claimed. Model/test fixes retain field security and
native ordinary behavior. Upgrade/source/concurrency steps were skipped after the
test-step failure and still require successful execution.

[Second CI run](https://github.com/LythenghuyKeo/ngo-erp-odoo20/actions/runs/42474555884)
reported 0 failures and 1 error out of 151 tests. The remaining fixture used a
company-A-only context while attempting to verify a donor-company mismatch; the
native contact access boundary correctly rejected company B before data validation.
The test now grants the existing multi-company actor access to both companies,
then asserts the cross-company integrity rule. This changes no application rights.
The next run includes the final default/conversion fixes and regressions.

## Actual-image and upgrade verification

[Third CI run](https://github.com/LythenghuyKeo/ngo-erp-odoo20/actions/runs/42474951831)
passed the fresh-install suite (0 failures/errors out of 153 selected tests), pinned
runtime source/API and repeatable-read inspection, installation over existing
grants/ordinary projects, both-addon upgrade suite (0 failures/errors out of 151
selected tests), and archived project/allocation/history verification. Exact
runtime markers were NGO11_RUNTIME_SOURCE_OK, NGO11_UPGRADE_SEED_OK,
NGO11_UPGRADE_VERIFY_OK and NGO11_UPDATE_CHECK_OK.

Its concurrency step failed at the shell observer's committed-total assertion:
request-level one-commit/one-serialization-retry and fresh-loser rejection had
passed, but cache invalidation alone retained an old repeatable-read observation
snapshot. The harness now ends that observation transaction before reading worker
commits. Independent review verified this harness-only fix leaves all outcome,
capacity and identity assertions intact; the complete subsequent run below verifies all nine cases.

## Final verification and review

[Passing CI run](https://github.com/LythenghuyKeo/ngo-erp-odoo20/actions/runs/42475499303)
on application/harness commit 049f34dfb043a18c700979a5903e362e2ec24062 completed
successfully. Fresh installation reported **0 failures/errors out of 153 selected
tests**; the both-addon update reported **0 failures/errors out of 151 selected
tests**. Native portal HTTP/token/collaborator regressions executed as part of the
suite. These are runner totals, not a coverage measurement.

Actual-image source/API and repeatable-read inspection, baseline seed → new addon
installation → ownership/data/document verification, and archived funding/history
retention after update all passed. The concurrency log contains **nine**
NGO11_RACE_REQUESTS_OK markers and final NGO11_CONCURRENCY_OK: every race required
one committed request, one serialization retry, a fresh rejected loser request,
and preserved capacity/identity assertions. Cases cover shared grant/project
ceilings, budget reduction, first allocation/company currency, first grant/donor,
first explicit/default analytic project, and analytic/customer project conversion.

Independent final code/security review and focused fix/regression/harness reviews
completed with no remaining actionable findings. Final local commands
`make devlog DATE=2026-11-08`,
`make quality RUFF=/private/tmp/ngo10-tools/bin/ruff`,
`git diff --check` and `git diff --cached --check` passed. Local Docker remains
unavailable, so runtime evidence comes from the disposable GitHub CI environment.

[PR #60](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/60) contains the
implementation and validation. Subsequent evidence-only documentation changes do
not change the tested application or harnesses. No persistent database was altered,
and no merge, image publish or deployment was performed. Project activation remains
deferred exactly as requested.
