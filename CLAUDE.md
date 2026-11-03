# Claude Code Project Instructions — NGO ERP on Odoo 20

@AGENTS.md

This repository is an NGO ERP built as custom addons on **Odoo 20 Community**, **PostgreSQL 16**,
**Docker Compose**, and **GitHub Actions**. Read [README.md](README.md) and
[architecture.md](architecture.md) before non-trivial work, then inspect the active checkout:
roadmaps, design proposals and open PRs are plans until the code exists on this branch.

`AGENTS.md` (imported above) is the single source of truth for **test file and test method
naming**. This file adds the workflow, Odoo rules, quality gates, and the documentation system.

---

## Orchestration Protocol (MANDATORY)

**All non-trivial instructions are decomposed before implementation.**

**Exception — cost threshold**: skip subagents when their cold-start cost (re-reading docs,
rebuilding Docker images, re-installing the addon in a fresh test DB) exceeds the work itself.
Small, sequential, or single-addon edits are done directly. Use subagents only for work that is
genuinely independent or large. Subagent tokens count fully against the rate limit: do not fan
out over tasks that touch the same files, prefer sequential work in one checkout over parallel
worktrees (each needs its own Compose project, volumes and image tag), and run one adequately
deep review pass, not several over the same diff.

### Step 0 — Clarify

Before decomposing, list ambiguities in scope, acceptance criteria, roles/permissions, data
migration, and edge cases, and ask the user to resolve them. A subagent that hits an ambiguity
that would materially change the outcome must surface it to the user before continuing.

### Step 1 — Decompose

Break the instruction into discrete tasks, each mapped to acceptance criteria and to the
addon files it touches (`models/`, `views/`, `security/`, `tests/`, `domain/`).

### Step 2 — Show the assignment table

Before calling any Agent tool, show:

```markdown
## Agent Assignment
| Agent | Type | Task |
|-------|------|------|
| ...   | ...  | ...  |
```

### Step 3 — Execute

Available agent types in this repo (there is no `.claude/agents/` catalog):

| Subagent type | Use for |
|---|---|
| `Explore` | Finding models, external IDs, inherited views, Odoo core examples in the container |
| `Plan` | Model design, migration/upgrade strategy, security role design |
| `general-purpose` | Multi-step implementation or research not covered above |

Run independent tasks in parallel only when they touch disjoint files.

### Step 4 — Documentation (MANDATORY, see § Documentation system)

After code changes: run `make devlog`, write the narrative from the generated facts, update or
add the task record, and run `make docs-check`.

### Step 5 — Mandatory final review

After all tasks, run **one** review over every changed file (the `/code-review` skill, or a
single `general-purpose` reviewer agent) and fix what it finds before reporting done.

```markdown
## Agent Assignment (Final Review)
| Agent | Type | Task |
|-------|------|------|
| code-reviewer | general-purpose (or /code-review) | Review and fix all changed files, including docs |
```

---

## Architecture and addon layout

Clean Architecture is **adapted to Odoo, not transplanted** (see architecture.md § 2):

```
addons/<addon>/
├── __manifest__.py   # depends, data files (groups before ACLs before views)
├── domain/           # Pure Python policies. Standard library only — no odoo imports
├── models/           # ORM fields, workflow actions, authorization, domain-error translation
├── views/            # XML views, actions, menus
├── security/         # res.groups XML, ir.access.csv, record rules
├── tests/            # Odoo TransactionCase tests; every module imported in tests/__init__.py
└── (wizards/ controllers/ reports/ data/ — only when a feature needs them)
```

- Do **not** add FastAPI routers, SQLAlchemy repositories, Alembic, DTO or port layers around
  Odoo-managed persistence. The ORM is the repository; module upgrade is the migration tool.
- Extend existing models with `_inherit`; use a new `_name` only for a new persistent concept.
- Declare every XML/CSV/data file in the manifest. Keep external IDs stable and namespaced.
- Use explicit re-exports in `__init__.py`: `from . import grant as grant`.

## Odoo 20 rules

- Verify APIs against the **running container's Odoo source**, not older Odoo examples.
- Access rights use `ir.access.csv` with header `id,name,model_id,group_id/id,operation,domain`
  and operation strings (`r`, `cru`, …). Do not paste `ir.model.access` permission columns.
- Use `<list>` views (not `<tree>`) and targeted XPath in inherited views.
- `@api.model_create_multi` for create overrides; preserve `super()` and return values.
- Errors: `ValidationError` for invalid data, `UserError` for invalid operations,
  `AccessError` for denied permissions.
- Python-only change → `make restart`; model/XML/security/manifest change → module upgrade.

---

## Security Rules (MANDATORY)

### Secrets

- **Never** hard-code or commit passwords, master passwords, API keys or tokens. Secrets live in
  `.env` (git-ignored); add placeholders only to `.env.example`. Never print `.env` contents.

### Authorization

- Every new model gets explicit least-privilege groups and `ir.access.csv` rows. No broad
  `base.group_user` CRUD.
- **The UI is not the boundary.** Hiding a button, `readonly`, `invisible` or a domain in XML does
  not secure an RPC call. Every public `action_*` method checks permissions on the server
  (pattern: `_check_manager_access()` in `addons/ngo_grants/models/grant.py`).
- One source of truth per role check: reuse the existing group check/helper instead of inlining
  a second group literal for the same operation.
- `sudo()` only in a narrow, commented, justified internal operation; never return privileged
  records or totals through broadly readable fields.
- Never trust a client-supplied context key as an authorization bypass.
- Multi-company: add company consistency checks and record rules; test cross-company access.

### Injection and data exposure

- Use the ORM. Raw SQL only with a stated reason (locking, migration), parameterized
  (`self.env.cr.execute(query, params)`), never string-formatted. Flush/invalidate cache around it.
- Do not use `t-raw`/`Markup()` on user-supplied content. Controllers declare `auth=`, validate
  input, and never expose stack traces or donor/funding data.
- Never log PII, donor details, passwords or tokens.

### Data safety

- Run tests only in disposable databases (`ngo_test`), never `ngo_dev`.
- Never run `docker compose down -v` or drop a database unless the user explicitly asks.
- Back up database **and** filestore together before an authorized migration.

---

## Code Quality Rules

- `make quality` must pass: Ruff lint, Ruff format check (CI pins Ruff 0.13.0, Python 3.12,
  line length 100), `scripts/validate_repo.py` (manifests, data files, **test file names and
  registration**), compileall, and `make docs-check`.
- `make test` (fresh install) / `make test-update` must pass for every changed addon. `make
  quality` does not prove installability — only an Odoo install/test run does.
- Tests: pure `domain/` rules get unit tests; ORM, workflows, ACLs and record rules get
  `TransactionCase` tests with **real non-admin users** (`new_test_user`), covering success,
  rejection, unauthorized access, and direct-call bypasses.
- No numeric coverage claims without an actual measurement.
- **No commented-out code.** Delete dead code; git keeps history. Explanatory comments are fine.
- Run `git diff --check` and review the full diff before finishing.

### Test naming (enforced, details in AGENTS.md)

| Rule | Example | Enforced by |
|---|---|---|
| File: `addons/<addon>/tests/test_<subject>.py`, lowercase snake_case | `test_funding_permissions.py` | `validate_repo.py` |
| File is imported in `tests/__init__.py` (`from . import test_x as test_x`) | — | `validate_repo.py` |
| Shared fixtures go in `tests/common.py`, not a `test_` file | `common.py` | `validate_repo.py` |
| Method: `test_<what>_<when>_<expected>` | `test_allocation_when_grant_limit_exceeded_rejects_approval` | review |

Apply to new or substantially changed tests; do not rename unrelated tests.

---

## Documentation system (MANDATORY, no drift)

The documentation repository lives in-tree. Layout and ownership: [docs/README.md](docs/README.md).

| Document | Path | When |
|---|---|---|
| Daily development log | `docs/daily/<developer>/YYYY-MM-DD.md` | Every day you change code |
| Task record | `docs/tasks/YYYY-MM-DD-short-task-name.md` | Every implemented task/PR |
| Design / decision | `docs/design/`, `docs/adr/NNNN-title.md` | Before building a new model or boundary |
| Setup / architecture | `README.md`, `architecture.md` | When behavior they describe changes |

### After writing code — generate the daily log

```bash
make devlog                 # today, developer = slug of `git config user.name`
make devlog DATE=2026-11-02 # another day (committed changes only)
```

`scripts/devlog.py` writes a **generated facts block** (commits, changed files, `+added/-removed`,
uncommitted changes) between `<!-- devlog:generated:start -->` and
`<!-- devlog:generated:end -->`. Re-running refreshes only that block and keeps the narrative.

Then fill in the narrative sections. Rules that keep docs honest:

1. **Never edit the generated block by hand** — re-run `make devlog`.
2. The narrative describes **only** files in the generated block. Every claim must be checkable
   in the diff; read the diff before writing, not your memory of the plan.
3. **Tests and checks run**: paste the exact commands and their actual result. If a check did
   not run, write `not run` and why. Never write "passes" for something not executed.
4. Proposed or follow-up work is labelled as such; it is never described as done.
5. Reference code by backticked repo paths (`addons/ngo_grants/models/grant.py`) — the checker
   uses them.
6. If code changes again after the log was written, re-run `make devlog` and update the
   narrative before committing.

### Drift check

`make docs-check` (also part of `make quality` and a CI step on every PR) runs
`scripts/check_docs.py` against the merge base with `origin/main` and fails when:

- a changed code file (`addons/`, `scripts/`, `docker/`, `.github/`, `Dockerfile`, `Makefile`,
  compose files) is not mentioned in any changed daily log or task record;
- a changed doc references a repo path that does not exist (and was not deleted here);
- a daily log's generated block lists a file this branch did not change.

---

## Development Commands

```bash
make setup          # create .env from .env.example (never overwrites)
make up             # build + start Odoo, PostgreSQL, Adminer
make ps / make logs # status / follow Odoo logs
make restart        # after Python-only edits
make upgrade DB=ngo_dev          # upgrade ngo_grants in a dev DB (user-authorized only)
make test TEST_DB=ngo_test       # fresh install + /ngo_grants tests
make test-update TEST_DB=ngo_test
make lint / make format / make format-check / make validate
make devlog         # generate/refresh today's daily log
make docs-check     # docs vs real change
make quality        # lint + format-check + validate + docs-check
```

Access: Odoo http://localhost:8069, Adminer http://localhost:8080 (both bound to 127.0.0.1).
Check the Makefile on the active branch: the addon list in `test` may differ between branches.

---

## Git and Pull Requests

- Branch from `main`: `feat/…`, `fix/…`, `docs/…`, `test/…`. Conventional Commits messages,
  scoped by addon: `feat(ngo_grants): …`.
- Stage files explicitly by name; never `git add -A`; never `--no-verify`.
- PR title in English with a Conventional Commits prefix. PR body follows the template in
  [docs/JUNIOR_TASKS.md](docs/JUNIOR_TASKS.md) (Problem, Scope, Approach, Security/data, Tests,
  Risks and rollback, Reviewer notes) and links the task record and daily log(s).
- Every number or table appears once; report checks that could not run.
- **Never merge or deploy on your own initiative.** Merging needs the user's explicit go-ahead
  each time, even with CI green. Publishing the GHCR image is not deployment.

---

## Definition of done

- [ ] Acceptance criteria implemented, server-side authorization tested with non-admin users
- [ ] `make quality` passes; `make test` (or `test-update`) passes, or the reason it could not run is recorded
- [ ] Daily log generated with `make devlog`, narrative matches the generated facts
- [ ] Task record added/updated in `docs/tasks/`
- [ ] `make docs-check` passes
- [ ] Final review done and findings fixed
