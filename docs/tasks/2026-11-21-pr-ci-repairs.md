# PR CI repairs

## Scope and acceptance

Repair the failing expense tests shared by PRs #62 and #63, then repair procurement documentation in PR #64. Preserve production access rights and require passing CI on each updated branch. Main image publishing was already successful; PR image publishing is intentionally skipped.

## Tasks

- [x] Inspect failed GitHub Actions logs and current Odoo runtime APIs.
- [x] Normalize per-record dates and handle cleared periods in `addons/ngo_expenses/models/grant.py`; return generic blockers without hidden expense dates.
- [x] Validate required values before insertion in `addons/ngo_expenses/models/expense_request.py`, preserving field defaults.
- [x] Repair real-user fixtures and API assertions in `addons/ngo_expenses/tests/test_expense_request.py`, `addons/ngo_expenses/tests/test_expense_permissions.py`, `addons/ngo_expenses/tests/test_expense_funding_guards.py` and `addons/ngo_expenses/tests/test_expense_budget_neutrality.py`.
- [x] Guard failure diagnostics and cleanup in `.github/workflows/ci-cd.yml` until ephemeral credentials exist, avoiding secondary Compose errors when early checks fail.
- [x] Complete Odoo verification and final review.

## Security and data

No ACL expansion or schema changes. Privileged expense reads only enforce blockers; they do not expose expense values. Tests use a new disposable database, with no persistent database upgrade or data deletion. Rollback is reverting the repair commit.

## Validation

`make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff` and `git diff --check` passed. Initial fresh Odoo runs exposed an incorrect company-boundary fixture expectation; corrected it to assert AccessError. Full upgrade run passed with 213 tests, zero failures and zero errors:

```bash
make test-update COMPOSE='docker compose --project-directory /Users/bp-keo/Downloads/odoo20-ngo-starter -f /Users/bp-keo/Downloads/odoo20-ngo-starter/compose.yaml -f /private/tmp/ngo-ci-override.yaml' TEST_DB=ngo_test_ci62_final ADDONS=ngo_grants,ngo_projects,ngo_expenses TEST_TAGS=/ngo_grants,/ngo_projects,/ngo_expenses
```

The temporary Compose override mounts this isolated checkout’s addons into the existing local Docker service configuration. Only a disposable database is used. A review-focused agent reviewed all changed code/docs, including security; no actionable findings remain. Fresh installation and the complete CI workflow will also run on the updated PR heads.

## Follow-up: concurrency stage

The first updated GitHub run passed static checks, fresh install, upgrade/history checks and NGO funding races, then exposed outdated fixtures in `scripts/check_ngo_expense_concurrency.py`. Fixed category code/description, unique project codes, committed setup rows for independent cursors, allocation decision names/reasons, and historical currency fixtures. The currency case accepts a new expense after an otherwise valid currency change only when no prior expense existed, then verifies the expense and grant currency match. Other retries remain rejected.

Executed against the disposable test database:

```bash
docker compose --project-directory /Users/bp-keo/Downloads/odoo20-ngo-starter -f /Users/bp-keo/Downloads/odoo20-ngo-starter/compose.yaml -f /private/tmp/ngo-ci-override.yaml run --rm -T odoo odoo shell -d ngo_test_ci62_final --no-http --stop-after-init < scripts/check_ngo_expense_concurrency.py
```

Result: all four scenarios passed and printed NGO14_CONCURRENCY_OK. The initial local execution exposed the currency retry expectation and was corrected before this passing run.
