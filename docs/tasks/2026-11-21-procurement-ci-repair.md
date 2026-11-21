# Procurement CI repair — PR #64

## Scope and completed tasks

- [x] Apply the shared expense repairs documented in `docs/tasks/2026-11-21-pr-ci-repairs.md`.
- [x] Format `addons/ngo_procurement/models/commitment.py`, `addons/ngo_procurement/tests/common.py`, `addons/ngo_procurement/tests/test_commitment.py` and `addons/ngo_projects/tests/test_budget_line.py` with pinned Ruff.
- [x] Add explicit reexports to `addons/ngo_procurement/__init__.py`, `addons/ngo_procurement/models/__init__.py` and `addons/ngo_procurement/tests/__init__.py`; remove the unused import from commitment tests.
- [x] Update `.github/workflows/ci-cd.yml` to install and test procurement on fresh and rehearsed upgrade databases.
- [x] Record the foundation's `addons/ngo_procurement/__manifest__.py` dependency declaration, `addons/ngo_procurement/security/ir.access.csv` company restriction/read access, and `addons/ngo_procurement/tests/pending_security_review.md` deferred native purchase workflow finding. These files were missing from the branch's implementation documentation; no new approval workflow is claimed.
- [x] Run fresh installation and tests of all four NGO addons.
- [x] Review code/workflow changes, including security. No actionable introduced faults found.

## Validation

```bash
make test COMPOSE='docker compose --project-directory /Users/bp-keo/Downloads/odoo20-ngo-starter -f /Users/bp-keo/Downloads/odoo20-ngo-starter/compose.yaml -f /private/tmp/ngo-ci64-override.yaml' TEST_DB=ngo_test_ci64 ADDONS=ngo_grants,ngo_projects,ngo_expenses,ngo_procurement TEST_TAGS=/ngo_grants,/ngo_projects,/ngo_expenses,/ngo_procurement
```

Passed: 227 tests, zero failures and zero errors, including procurement. The temporary override mounts the isolated branch's addons. Shared concurrency scenarios passed locally as recorded in the shared task record. `make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff` and `git diff --check` pass. Full workflow verification follows the PR push.

## Security, data and rollback

Formatting and import changes preserve existing model behavior and ACLs. No schema changes, persistent database upgrades, merges or deployments. The existing deferred native purchase approval finding remains outside this CI repair; the addon is a commitment foundation, not enabled purchasing automation. Revert the repair commits to roll back.

## Funding race follow-up

The first expanded GitHub workflow passed install and upgrade, then the customer conversion race produced one commit and one direct policy rejection. `scripts/check_ngo_project_concurrency.py` previously required the loser to receive a PostgreSQL serialization error. Accept either a serialization retry or direct policy rejection, while still requiring exactly one commit, a rejected fresh retry and all existing final-state capacity/company assertions. No production code changed.

```bash
docker compose --project-directory /Users/bp-keo/Downloads/odoo20-ngo-starter -f /Users/bp-keo/Downloads/odoo20-ngo-starter/compose.yaml -f /private/tmp/ngo-ci64-override.yaml run --rm -T odoo odoo shell -d ngo_test_ci64 --no-http --stop-after-init < scripts/check_ngo_project_concurrency.py
```

Both the original harness reproduction and the updated harness passed all nine scenarios locally. The updated run printed NGO11_CONCURRENCY_OK. Full GitHub rerun remains pending.
