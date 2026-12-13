# Odoo 20 review checklist (OCA-aligned)

Tick only what you verified in the code. Cite `file:line` for every defect.

## 1. Authorization and exposure
- [ ] Every new model has `ir.access.csv` rows (header `id,name,model_id,group_id/id,operation,domain`)
      with least-privilege groups. No broad CRUD for `base.group_user`.
- [ ] Every public `action_*` and workflow method checks the role on the server
      (reuse the helper such as `_check_manager_access()` in `ngo_grants`). `invisible`,
      `readonly` and view domains are not a boundary.
- [ ] Public methods that mutate state cannot be reached by a user lacking the group via RPC.
- [ ] `sudo()` is narrow, commented, and does not leak privileged records or totals through
      readable fields, computed fields or `read_group`.
- [ ] No client context key (`context.get(...)`) bypasses a check.
- [ ] Record rules exist where records are company or owner scoped. Global rules use
      `company_ids`, not `user.company_id`.
- [ ] Controllers set `auth=`, validate input, return no stack traces or donor/funding data.
- [ ] No `t-raw`, `Markup()` on user content, `eval`/`safe_eval` on user input.
- [ ] No secrets, personal or donor data in code, logs, docs, fixtures or PR text.

## 2. Data integrity
- [ ] `Monetary` fields have an explicit `currency_field`. No arithmetic across currencies
      without conversion. Rounding via `currency.round` or `float_compare`/`float_is_zero`.
- [ ] Invariants are enforced twice where cheap: `@api.constrains` or SQL constraint, plus the
      domain rule. Constraints list the right fields and raise `ValidationError`.
- [ ] Multi-company: `company_id` default and consistency checks across related records
      (`check_company=True` or explicit constraint). Cross-company access is tested.
- [ ] Concurrency: check-then-write on shared totals (budget, reservation) takes a lock
      (`SELECT ... FOR UPDATE` with parameters, or equivalent) and flushes/invalidates around raw SQL.
- [ ] `unlink`, archive and state transitions cannot orphan or double-count dependent records.
- [ ] Idempotency: repeated `action_*` calls and cron reruns do not duplicate effects.

## 3. Upgrade and install safety
- [ ] Manifest: `depends` complete and minimal, every XML/CSV/data file listed, load order is
      groups, access CSV, then views. Version bumped for schema changes.
- [ ] External IDs are stable and namespaced. No renamed XML IDs without migration.
- [ ] New required field on an existing model has a default or a `pre/post-migrate` script.
      Migration and rollback are documented.
- [ ] `noupdate` is used correctly for seed data and record rules.
- [ ] Fresh install and upgrade both pass (`make test`, `make test-update`).

## 4. Correctness and Odoo 20 API
- [ ] `<list>` not `<tree>`. Targeted XPath in inherited views. No deprecated `attrs`/`states`.
- [ ] `@api.model_create_multi` on `create`, `super()` result returned. `write` and `unlink`
      overrides call `super()` and handle recordsets, not single records.
- [ ] `@api.depends` lists every field the compute reads, including dotted paths. Stored
      computes have a sensible `store`/`recursive`. No writes inside computes.
- [ ] No `self.env.cr.commit()` or rollback in model code. No `print`. Use `_logger` with
      lazy `%s` args and no personal data.
- [ ] Errors: `ValidationError` invalid data, `UserError` invalid operation, `AccessError`
      denied. Messages wrapped in `_()` with no f-strings, translatable and actionable.
- [ ] Raw SQL: parameterized, justified in a comment, no string formatting of values.
- [ ] N+1: no `search`/`browse`/`.mapped` inside loops over large sets. Use `read_group`,
      `_read_group`, batch `search` and prefetch. Indexes on frequently filtered fields.
- [ ] `domain/` stays pure Python with no `odoo` imports. Models stay thin adapters.
- [ ] No dead or commented-out code, no broad `except Exception: pass`.

## 5. Tests
- [ ] Pure `domain/` rules have unit tests. ORM and workflows use `TransactionCase`.
- [ ] Authorization tested with real non-admin users (`new_test_user`): success, rejection,
      unauthorized access, and direct method calls that skip the UI.
- [ ] Edge cases: zero, negative, boundary amounts, currency mismatch, cross-company,
      repeated calls, concurrent reservation where relevant.
- [ ] Bug fix has a regression test that fails without the fix.
- [ ] Naming `test_<what>_<when>_<expected>`, file `test_<subject>.py`, imported in
      `tests/__init__.py`, shared fixtures in `tests/common.py`.
- [ ] Tests assert behavior, not just that no exception was raised.

## 6. Docs and hygiene
- [ ] README, `docs/architecture.md`, and `docs/design/` or `docs/adr/` updated; proposed
      work is labeled proposed. `make docs-check` passes.
- [ ] `make quality` passes (Ruff 0.13.0, py312, line length 100).
- [ ] `git diff --check` is clean; no unrelated changes, no secrets, no `.env`.
- [ ] Conventional Commit with addon scope, branch name `feat|fix|docs|test/...`, PR uses
      `.github/pull_request_template.md`.
