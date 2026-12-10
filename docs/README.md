# Documentation repository

All project documentation lives in this Git repository, next to the code it describes, so every
change to behavior and its documentation are reviewed in the same pull request.

## Layout

| Path | Contents | Owner | Updated |
|---|---|---|---|
| `README.md` | Setup, daily commands, troubleshooting | Everyone | When setup or commands change |
| `docs/architecture.md` | Architecture, module boundaries, roadmap | Tech lead | When a boundary changes |
| `AGENTS.md` | Rules for all coding agents: orchestration, Odoo, security, quality, test naming, docs | Tech lead | Rarely |
| `CLAUDE.md` | Claude Code entry point; imports `AGENTS.md` and adds Claude-only notes | Tech lead | Rarely |
| `docs/daily/<developer>/YYYY-MM-DD.md` | Daily development log | Each developer | Every day code changes |
| `docs/tasks/YYYY-MM-DD-short-task-name.md` | Implementation record per task/PR | Task author | With the PR |
| `docs/design/` | Feature designs before implementation | Task author | Before building |
| `docs/adr/NNNN-short-title.md` | Architecture decision records | Tech lead | When a decision is made |
| `docs/JUNIOR_TASKS.md` | Onboarding tasks, PR template, review checklist | Tech lead | Per sprint |
| `docs/AI_DEVELOPMENT_WORKFLOW.md` | Reusable prompt for coding agents | Tech lead | Rarely |

Developer folder names under `docs/daily/` are the slug of `git config user.name`
(for example `Lythenghuy Keo` → `lythenghuy-keo`). Pass `--developer` to `scripts/devlog.py` to
override it.

## Grant and project contracts

- [NGO-03 investigation](design/ngo-03-project-grant-design.md) — alternatives and Odoo reuse evidence.
- [ADR-0003](adr/0003-project-grant-allocation.md) — project reuse and explicit allocation decision.
- [NGO-07 data contract](design/ngo-07-grant-project-contract.md) — current relationship, identifier, company, retention and approval contract; awaiting final team sign-off.
- [NGO-04 finance requirements](design/ngo-04-grant-budget-reporting.md) — downstream budgets and reporting; no allocation ORM implementation yet.
- [NGO-16 financial reporting contract](design/ngo-16-financial-reporting-contract.md) — requester-approved current-state policies, authoritative source mappings, worksheet schema and operational dependency limits.
- [NGO-16 reconciliation worksheet](examples/ngo-16-reconciliation.csv) — fictional source records and independent expected totals; validate with `make reconciliation-check`.
- [NGO-16 implementation record](tasks/2026-11-21-ngo-16-contract.md) — executed verification and remaining integration work.

## Daily development log

Generate it after writing code:

```bash
make devlog
```

The file has two parts:

1. **Generated facts** (between the `devlog:generated` markers): branch, commits, changed files
   with line counts, and uncommitted changes. Produced from Git by `scripts/devlog.py`; never edit
   by hand, re-run instead.
2. **Narrative** written by the developer or coding agent:
   - *Summary* — what changed and why, for the listed files only.
   - *Tests and checks run* — exact commands and real results; `not run` with the reason otherwise.
   - *Decisions and notes* — design choices, upgrade/migration impact, task record links.
   - *Blockers and next steps*.

## Task record

One per implemented task, named `docs/tasks/YYYY-MM-DD-short-task-name.md`. Sections: summary of
changes, authorization flow (diagram if roles change), code examples copied from the real files,
verification (commands and results), scope and limitations. See
[the grant access-control record](tasks/2026-11-02-grant-access-control.md).

## Keeping docs in sync with code

`make docs-check` (in `make quality` and in CI on every PR) compares the docs changed on the
branch with the actual diff against `origin/main` and fails if:

- a changed code file is not mentioned in a changed daily log or task record;
- a changed doc points to a repo path that does not exist;
- a daily log's generated block lists a file the branch did not change.

- [NGO-10 grant approval lifecycle](design/ngo-10-grant-approval.md)
- [NGO-10 implementation and validation](tasks/2026-11-08-ngo-10-grant-approval.md)

- [NGO-11 project registry and full allocations](design/ngo-11-project-registry.md)
- [NGO-11 implementation and verification](tasks/2026-11-08-ngo-11-project-registry.md)
