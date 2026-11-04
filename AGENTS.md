# Agent Instructions — NGO ERP on Odoo 20

**For AI coding agents: Codex, Cursor, Cody, Claude Code, and other assistants.**

This file is the single source of truth for how any agent works in this repository. Tool-specific
notes live at the end (Claude Code also reads [CLAUDE.md](CLAUDE.md), which imports this file).
Read [README.md](README.md) and [docs/architecture.md](docs/architecture.md) before changing the application.
Preserve unrelated local work and keep each task within scope.

---

## Orchestration Protocol (MANDATORY)

**All non-trivial instructions are orchestrated.** Any instruction that needs code changes,
investigation across several files, or running the stack is non-trivial. Do not implement it
without first decomposing it into tasks and disclosing who does what.

**Exception — cost threshold**: do not spawn subagents when their cold start (re-reading docs,
rebuilding the Docker image, re-installing the addon in a fresh test database) costs more than
the work itself. Small, sequential or single-addon edits are done directly by the orchestrator,
still listed in the table below. Do not fan out over tasks that touch the same files, and run
one adequately deep review pass rather than several over the same diff.

Before starting, show the user the assignment table in English, in exactly this format:

```markdown
## Agents Assign
| Agent | Type | Task |
|-------|------|------|
| ...   | ...  | ...  |
```

List every agent before running agents in parallel.

### Workflow

1. **Clarify** — List ambiguities (scope, acceptance criteria, roles and permissions, data
   migration, edge cases) and ask the user before starting. If one appears mid-task that would
   materially change the outcome, stop and ask.
2. **Decompose** — Split the instruction into tasks, each mapped to acceptance criteria and to the
   addon files it touches (`models/`, `views/`, `security/`, `tests/`, `domain/`).
3. **Assign** — Show the table above before or when delegation happens.
4. **Execute** — Work through the tasks one by one, keeping the task record
   `docs/tasks/YYYY-MM-DD-short-task-name.md` current as tasks complete.
5. **Document** — Run `make devlog`, write the daily-log narrative from the generated facts, and
   run `make docs-check` (see § Documentation system).
6. **Final review** — After all tasks, review every changed file (code and docs) with a
   review-focused agent, fix every actionable finding, and only then report done.

Investigation-only or review-only requests still get the assignment table, but skip the task
record, daily log and fix phase unless the user approves follow-up edits.

### Task types

| Task type | Approach |
|---|---|
| Design / new model | Design note in `docs/design/` (or an ADR in `docs/adr/`) reviewed before code |
| Feature | `domain/` rule → `models/` → `security/` → `views/` → `tests/` → manifest → docs |
| Bug fix | Reproduce with a failing Odoo test → fix → verify with `make test` |
| Refactor | Tests pass before and after; no behavior change |
| Security / roles | Apply § Security Rules; test with real non-admin users |
| Schema change | Model fields + manifest/version bump → `make test` (fresh) and `make test-update` (upgrade) → document migration and rollback |

---

## Architecture and addon layout

Clean Architecture is **adapted to Odoo, not transplanted** (docs/architecture.md § 2).

```
addons/<addon>/
├── __manifest__.py   # depends; data files ordered groups → access CSV → views
├── domain/           # Pure Python policies. Standard library only, no odoo imports
├── models/           # ORM fields, workflow actions, authorization, domain-error translation
├── views/            # XML views, actions, menus
├── security/         # res.groups XML, ir.access.csv, record rules
├── tests/            # Odoo TransactionCase tests, each imported in tests/__init__.py
└── (wizards/ controllers/ reports/ data/ — only when a feature needs them)
```

- Do **not** add FastAPI routers, SQLAlchemy repositories, Alembic, DTO or port layers around
  Odoo-managed persistence. The ORM is the repository; module upgrade is the migration tool.
- Extend existing models with `_inherit`; use a new `_name` only for a new persistent concept.
  Use `TransientModel` only for temporary wizards.
- Declare every XML/CSV/data file in the manifest. Keep external IDs stable and namespaced.
- Use explicit re-exports in `__init__.py`: `from . import grant as grant`.
- Treat roadmaps, design proposals and open PRs as plans until the code exists on your branch.

## Odoo 20 rules

- Verify APIs against the **running container's Odoo source**, not older Odoo examples.
- Access rights use `ir.access.csv` with header `id,name,model_id,group_id/id,operation,domain`
  and operation strings (`r`, `cru`, …). Do not paste `ir.model.access` permission columns.
- Use `<list>` views (not `<tree>`) and targeted XPath in inherited views.
- `@api.model_create_multi` for create overrides; preserve `super()` and its return value.
- Errors: `ValidationError` for invalid data, `UserError` for invalid operations,
  `AccessError` for denied permissions.
- Do not commit inside model methods; Odoo owns the transaction.
- Money: `Monetary` with an explicit currency; never sum mixed currencies.
- Python-only change → `make restart`; model/XML/security/manifest change → module upgrade.

---

## Security Rules (MANDATORY)

Apply to every change. For roles, access rights, `sudo()`, controllers or raw SQL, do a dedicated
security review pass before finishing.

### Secrets

- **Never** hard-code or commit passwords, the Odoo master password, API keys or tokens.
  Secrets live in `.env` (git-ignored); add placeholders only to `.env.example`.
- Never print `.env` contents or put credentials in logs, docs or PR bodies.

### Authorization

- Every new model gets explicit least-privilege groups and `ir.access.csv` rows. No broad
  `base.group_user` CRUD.
- **The UI is not the boundary.** `invisible`, `readonly`, hidden buttons and view domains do not
  stop an RPC call. Every public `action_*` method checks permissions on the server (pattern:
  `_check_manager_access()` in `addons/ngo_grants/models/grant.py`).
- One source of truth per role check: reuse the existing helper instead of inlining a second
  group literal for the same operation.
- `sudo()` only in a narrow, commented, justified operation; never expose privileged records or
  totals through broadly readable fields.
- Never trust a client-supplied context key as an authorization bypass.
- Multi-company: company consistency checks plus record rules; test cross-company access.

### Injection and data exposure

- Use the ORM. Raw SQL only with a stated reason (locking, migration), parameterized
  (`self.env.cr.execute(query, params)`), never string-formatted; flush and invalidate around it.
- No `t-raw`/`Markup()` on user-supplied content. Controllers declare `auth=`, validate input,
  and never return stack traces or donor/funding data.
- Never log PII, donor details, passwords or tokens.
- Pin versions: the Odoo image tag in `Dockerfile`, Ruff in CI.

### Data safety

- Run tests only in disposable databases (`ngo_test`), never `ngo_dev`.
- Never run `docker compose down -v`, drop a database or upgrade a persistent database without
  the user's explicit instruction. Back up database **and** filestore together before migrations.

---

## Code Quality Rules

- `make quality` must pass: Ruff lint, Ruff format check (CI pins Ruff 0.13.0, Python 3.12,
  line length 100), `scripts/validate_repo.py`, compileall, and `make docs-check`.
- `make test` (fresh install) and, for schema changes, `make test-update` must pass for every
  changed addon. `make quality` does not prove installability; only an Odoo run does.
- Unit-test pure `domain/` rules. Test ORM, workflows, ACLs and record rules with
  `TransactionCase` and **real non-admin users** (`new_test_user`): success, rejection,
  unauthorized access and direct-call bypasses.
- No numeric coverage claim without an actual coverage measurement.
- **No commented-out code.** Delete dead code; Git keeps history.
- Run `git diff --check` and review the full diff before finishing.

## Test file names

- Name Python test files `test_<subject>.py`, using lowercase snake_case.
- For Odoo addons, place them in `addons/<addon>/tests/`. Examples include
  `test_grant.py`, `test_allocation.py`, and `test_funding_permissions.py`.
- Use `test_<entity>_factory.py` only when the file specifically tests that
  entity's factory. The factory suffix is not required for other test files.
- Import each Odoo test module in the addon's `tests/__init__.py`. File naming
  alone does not register the module with Odoo's test runner.
- Shared fixtures go in `tests/common.py`, not in a `test_` file.
- `scripts/validate_repo.py` enforces the file name and registration rules.

## Test function and method names

- Use descriptive names in the form `test_<what>_<when>_<expected>`.
- Example: `test_allocation_when_grant_limit_exceeded_rejects_approval`.
- `_then_` is optional wording, not an additional required naming segment.
- File naming and function naming are separate rules. A function naming rule
  does not prescribe a test filename, and a test directory setting does not
  prescribe either naming convention.

## Applying the test conventions

- Apply the conventions to new tests and tests substantially changed by the
  current task. Do not rename unrelated existing tests solely for consistency.
- Add or update meaningful tests alongside implementation changes.
- Naming compliance does not establish test coverage.

---

## Documentation system (MANDATORY, no drift)

Documentation lives in this repository; the index is [docs/README.md](docs/README.md).

| Document | Path | When |
|---|---|---|
| Daily development log | `docs/daily/<developer>/YYYY-MM-DD.md` | Every day you change code |
| Task record | `docs/tasks/YYYY-MM-DD-short-task-name.md` | Every implemented task/PR |
| Design / decision | `docs/design/`, `docs/adr/NNNN-title.md` | Before a new model or boundary |
| Setup / architecture | `README.md`, `docs/architecture.md` | When described behavior changes |

After writing code:

```bash
make devlog                 # today; developer = slug of `git config user.name`
make devlog DATE=2026-11-02 # another day (committed changes only)
make docs-check             # docs vs the real diff against origin/main
```

`scripts/devlog.py` writes a **generated facts block** (commits, changed files with line counts,
uncommitted changes) between the `devlog:generated` markers and keeps the narrative on refresh.

Rules that keep docs honest:

1. Never edit the generated block by hand; re-run `make devlog`.
2. The narrative describes only files in the generated block. Read the diff before writing.
3. *Tests and checks run* lists exact commands and real results; anything not executed is
   written as `not run` with the reason.
4. Proposed or follow-up work is labelled as such, never described as done.
5. Reference files by backticked repo paths (the checker reads them). Do not backtick branch
   names that look like paths.
6. If code changes after the log was written, re-run `make devlog` and update the narrative.

`make docs-check` (in `make quality` and CI on every PR) fails when a changed code file is not
mentioned in a changed daily log or task record, a changed doc references a missing path, a
generated block lists a file the branch did not change, or `TODO:` placeholders remain.

---

## Language

Code, comments, identifiers, tests, docs, commit messages, PR titles and PR bodies are in English.
Do not translate identifiers, paths, log lines or quoted user text.

## Git and Pull Requests

- Branch from `main`: `feat/…`, `fix/…`, `docs/…`, `test/…`. Never commit directly to `main`.
- Conventional Commits scoped by addon: `feat(ngo_grants): …`. Stage files by name; never
  `git add -A`; never `--no-verify`.
- PR body uses the template in [docs/JUNIOR_TASKS.md](docs/JUNIOR_TASKS.md) (Problem, Scope,
  Approach, Security/data, Tests, Risks and rollback, Reviewer notes) and links the task record
  and daily log(s). Each number or table appears once; report checks that could not run.
- **Never merge or deploy on your own initiative.** Merging needs the user's explicit go-ahead
  each time, even with CI green. Publishing the GHCR image is not deployment.

---

## Project structure

```
.
├── addons/ngo_grants/     # Starter addon (domain/, models/, security/, views/, tests/)
├── docker/start-odoo.sh   # Container entrypoint
├── docs/
│   ├── architecture.md    # Architecture and roadmap
│   ├── README.md          # Documentation index
│   ├── daily/             # Daily logs per developer (generated facts + narrative)
│   ├── tasks/             # Task records
│   ├── JUNIOR_TASKS.md    # Onboarding tasks, PR template, review checklist
│   └── AI_DEVELOPMENT_WORKFLOW.md
├── scripts/
│   ├── validate_repo.py   # Manifests, data files, test naming/registration
│   ├── devlog.py          # Generates daily logs from Git
│   └── check_docs.py      # Docs drift check
├── .github/workflows/ci-cd.yml  # Lint, docs check, Odoo install + tests, GHCR publish
├── AGENTS.md              # This file (all agents)
├── CLAUDE.md              # Claude Code entry point, imports this file
├── compose.yaml           # Odoo, PostgreSQL, Adminer (compose.override.yaml mounts addons)
├── Dockerfile             # Pinned Odoo 20 image + addons
├── Makefile               # All commands (`make help`)
├── ruff.toml              # Ruff config
└── .env.example           # Credential placeholders (copy to .env)
```

## Development environment

```bash
make setup          # create .env from .env.example (never overwrites); set passwords
make up             # build + start Odoo, PostgreSQL, Adminer
make ps / make logs # status / follow Odoo logs
make restart        # after Python-only edits
make test TEST_DB=ngo_test         # fresh install + tests
make test-update TEST_DB=ngo_test  # upgrade + tests
make quality        # lint + format-check + validate + docs-check
```

Odoo http://localhost:8069, Adminer http://localhost:8080 (both bound to 127.0.0.1). The test
addon list in the Makefile may differ between branches; check it on yours.

---

## Agent-specific notes

### Codex / Cursor / Cody

- Act as orchestrator first: say so, present the task breakdown and the `Agents Assign` table,
  then delegate.
- There is no `.codex/agents/` catalog in this repository. Map each task to the closest generic
  role and put that role in the table's *Type* column:

  | Type | Use for |
  |---|---|
  | Planner | Model design, migration strategy, role design |
  | Explorer | Finding models, external IDs, inherited views, Odoo core examples |
  | Implementer | Code, views, security files, tests |
  | Security reviewer | ACLs, record rules, `sudo()`, controllers, raw SQL |
  | Code reviewer | Mandatory final review of all changed files |

- If the runtime cannot spawn subagents, still show the table and run the tasks yourself in order.
- Finish with the final review and fix its findings before reporting completion.

### Claude Code

- See [CLAUDE.md](CLAUDE.md) for Claude-specific agent types and review commands.

---

## Definition of done

- [ ] Acceptance criteria implemented; server-side authorization tested with non-admin users
- [ ] `make quality` passes; `make test` (and `test-update` for schema changes) passes, or the
      reason it could not run is recorded
- [ ] Daily log generated with `make devlog`; narrative matches the generated facts
- [ ] Task record added or updated in `docs/tasks/`
- [ ] `make docs-check` passes
- [ ] Final review done and its findings fixed
