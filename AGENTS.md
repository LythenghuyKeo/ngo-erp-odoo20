# Agent Instructions

Rules for every coding agent in this repository (Claude Code, Codex, Cursor and others).
[CLAUDE.md](CLAUDE.md) imports this file. Read [README.md](README.md) and
[docs/architecture.md](docs/architecture.md) before changing the application. Keep each task in
scope and keep unrelated local work.

## Workflow

Split any change that touches code, several files or the running stack into tasks. Before you
start, show the user this table in English:

```markdown
## Agents Assign
| Agent | Type | Task |
|-------|------|------|
| ...   | ...  | ...  |
```

1. **Clarify.** Ask about unclear scope, roles, permissions, data migration and edge cases. Ask
   again if something new would change the result.
2. **Plan.** Split the work into tasks, each with acceptance criteria and the files it touches.
3. **Do the work.** Do small or single-addon edits yourself. Use subagents only when they save
   time, and never for tasks that edit the same files.
4. **Update docs.** Edit the docs the change affects and run `make docs-check`.
5. **Review once.** Review every changed file (code and docs) in one pass, fix each real
   finding, then report done.

Investigation-only requests still get the table, but no edits unless the user approves them.

| Task | Approach |
|---|---|
| New model | Write a design note in `docs/design/` or an ADR in `docs/adr/` first |
| Feature | `domain/` rule → `models/` → `security/` → `views/` → `tests/` → manifest → docs |
| Bug fix | Write a failing test, fix it, run `make test` |
| Refactor | Tests pass before and after, with no behavior change |
| Roles or security | Follow the security rules below and test with non-admin users |
| Schema change | Bump the manifest version, run `make test` and `make test-update`, document migration and rollback |

## Architecture

Use Clean Architecture only where it fits Odoo (see [docs/architecture.md](docs/architecture.md)).

```text
addons/<addon>/
├── __manifest__.py   # depends; data files ordered: groups, access CSV, views
├── domain/           # Pure Python rules. Standard library only, no odoo imports
├── models/           # Fields, workflow actions, authorization, error translation
├── views/            # Views, actions, menus
├── security/         # Groups, ir.access.csv, record rules
├── tests/            # TransactionCase tests, imported in tests/__init__.py
└── wizards/, controllers/, reports/, data/   # Only when a feature needs them
```

- The ORM is the repository and module upgrade is the migration tool. Do not add FastAPI,
  SQLAlchemy, Alembic, DTO or port layers.
- Extend models with `_inherit`. Add a new `_name` only for a new persistent concept. Use
  `TransientModel` only for wizards.
- List every XML, CSV and data file in the manifest. Keep external IDs stable and namespaced.
- Re-export explicitly in `__init__.py`: `from . import grant as grant`.
- A design or open PR is a plan until its code is on your branch.

## Odoo 20

- Check APIs against the running container's Odoo source, not older examples.
- Access rights go in `ir.access.csv` with the header
  `id,name,model_id,group_id/id,operation,domain` and operations like `r` or `cru`.
- Use `<list>` views, not `<tree>`. Use targeted XPath in inherited views.
- Use `@api.model_create_multi` on `create` and keep the `super()` return value.
- Raise `ValidationError` for invalid data, `UserError` for invalid operations and
  `AccessError` for denied access.
- Never commit inside a model method. Odoo owns the transaction.
- Use `Monetary` with an explicit currency. Never add amounts in different currencies.
- Python-only change: `make restart`. Model, XML, security or manifest change: upgrade the module.

## Security

Apply these to every change. For roles, access rights, `sudo()`, controllers or raw SQL, do a
separate security review.

**Secrets**
- Never commit passwords, the master password, API keys or tokens. Secrets live in `.env`
  (git-ignored). Add placeholders to `.env.example` only.
- Never print `.env` or put credentials in logs, docs or PR bodies.

**Authorization**
- Give every new model least-privilege groups and `ir.access.csv` rows. Do not give
  `base.group_user` broad CRUD.
- The UI is not a boundary. `invisible`, `readonly` and view domains do not stop an RPC call.
  Every public `action_*` method must check permissions on the server, like
  `_check_manager_access()` in `addons/ngo_grants/models/grant.py`.
- Reuse the existing role-check helper instead of repeating a group check.
- Use `sudo()` only for a narrow, commented, justified step. Never expose privileged records or
  totals through broadly readable fields.
- Never let a client-supplied context key bypass authorization.
- For multi-company data, check company consistency, add record rules and test cross-company access.

**Injection and data exposure**
- Use the ORM. Use raw SQL only for a stated reason (locking, migration), with parameters
  (`self.env.cr.execute(query, params)`), never string formatting. Flush and invalidate around it.
- Never use `t-raw` or `Markup()` on user content. Controllers must set `auth=`, validate input
  and never return stack traces or donor or funding data.
- Never log personal data, donor details, passwords or tokens.
- Pin the Odoo image tag in `Dockerfile` and Ruff in CI.

**Data safety**
- Run tests only in disposable databases (`ngo_test`), never `ngo_dev`.
- Never run `docker compose down -v`, drop a database or upgrade a persistent database unless the
  user says so. Back up the database and filestore together before migrations.

## Code quality

- `make quality` must pass: Ruff lint and format (CI pins Ruff 0.13.0, Python 3.12, line length
  100), `scripts/validate_repo.py`, compileall and the docs link check.
- `make test` (fresh install) must pass for each changed addon. For schema changes, `make test-update`
  must pass too. `make quality` does not prove an addon installs.
- Unit-test pure `domain/` rules. Test the ORM, workflows, access rights and record rules with
  `TransactionCase` and real non-admin users (`new_test_user`). Cover success, rejection,
  unauthorized access and direct calls that skip the UI.
- Do not claim a coverage number unless you measured it.
- No commented-out code. Git keeps history.
- Run `git diff --check` and read the full diff before finishing.

## Tests

- File names: `test_<subject>.py` in lowercase snake_case, in `addons/<addon>/tests/`
  (for example `test_grant.py`). Use `test_<entity>_factory.py` only for a factory test.
- Import every test module in `tests/__init__.py`. Odoo does not find tests by file name alone.
- Put shared fixtures in `tests/common.py`.
- Function names: `test_<what>_<when>_<expected>`, for example
  `test_allocation_when_grant_limit_exceeded_rejects_approval`.
- Apply these rules to new and heavily changed tests. Do not rename old tests only for style.
- `scripts/validate_repo.py` checks file names and registration.
- A good test name does not prove coverage.

## Documentation

Docs live next to the code. Put design notes in `docs/design/` and decisions in `docs/adr/`
before adding a model or boundary. Update `README.md` and `docs/architecture.md` when the
behavior they describe changes. Label proposed work as proposed, never as done.
`make docs-check` fails on broken Markdown links.

## Language

Write code, comments, docs, commit messages and PR text in English. Do not translate
identifiers, paths, log lines or quoted text.

## Git and pull requests

- Branch from `main` as `feat/…`, `fix/…`, `docs/…` or `test/…`. Never commit to `main`.
- Use Conventional Commits with the addon as scope: `feat(ngo_grants): …`. Stage files by
  name. Never use `git add -A` or `--no-verify`.
- Fill in `.github/pull_request_template.md`. Show each number once and list any check you
  could not run.
- Never merge or deploy on your own. Merging needs the user's explicit go-ahead every time, even
  when CI is green. Publishing the image is not a deployment.

## Commands

```bash
make setup                          # Create .env from .env.example
make up                             # Build and start Odoo, PostgreSQL, Adminer
make restart                        # After Python-only edits
make test TEST_DB=ngo_test          # Fresh install and tests
make test-update TEST_DB=ngo_test   # Upgrade and tests
make quality                        # Lint, format, repo checks, link check
```

Odoo runs at http://localhost:8069 and Adminer at http://localhost:8080, both on `127.0.0.1`.
The addon list in the Makefile can differ between branches, so check it on yours.

## Definition of done

- [ ] Acceptance criteria are met and server-side authorization is tested with non-admin users
- [ ] `make quality` passes
- [ ] `make test` passes (and `make test-update` for schema changes), or the reason it could not
      run is written down
- [ ] Affected docs are updated and `make docs-check` passes
- [ ] The final review is done and its findings are fixed
