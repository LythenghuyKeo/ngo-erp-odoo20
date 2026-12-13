---
name: odoo-code-review
description: Senior OCA-style review of Odoo 20 changes in this NGO ERP repo before merge. Use when asked to review a diff, branch or PR, to check that an addon is production ready, or before reporting a feature, fix or schema change done. Covers correctness, server-side authorization, record rules, multi-company, currency, concurrency, upgrade safety, tests and docs.
---

# Odoo 20 senior code review (OCA practice)

Review as an OCA maintainer would: find defects that break production, not style taste.
Project rules live in [AGENTS.md](../../../AGENTS.md). Do not restate them, enforce them.
Detailed checklist: [references/checklist.md](references/checklist.md).

## Scope

1. Target = the argument (PR number, branch, path) or `git diff main...HEAD` plus unstaged and
   untracked files (`git status --short`). Read every changed file in full, code and docs.
2. Read the addon's `__manifest__.py` and the design note in `docs/design/` for the feature.
3. Check Odoo APIs against the running container source (`docker compose exec odoo ...`) or the
   pinned image, never older Odoo versions from memory.

## Procedure

1. **Mechanical pass.** Run `python3 scripts/review_precheck.py` (flags known anti-patterns in
   changed files), then `make quality`. Run `make test TEST_DB=ngo_test` for each changed addon
   and `make test-update TEST_DB=ngo_test` for schema changes. Never use `ngo_dev`. If a check
   cannot run, report it as not run with the reason.
2. **Judgment pass.** Walk the checklist, in this order of severity:
   1. Authorization and data exposure (ACL, record rules, `sudo()`, `action_*` checks, context bypass)
   2. Data integrity (constraints, currency, multi-company, concurrency and locking)
   3. Upgrade safety (manifest version, migration, data files, external IDs, rollback)
   4. Correctness and Odoo 20 API use
   5. Tests (non-admin users, rejection paths, direct calls that skip the UI)
   6. Docs and PR hygiene
3. **Verify each finding** against the code before reporting. Drop anything you cannot
   point to by `file:line` with a concrete failing scenario.
4. If roles, ACL, `sudo()`, controllers or raw SQL changed, also run `/security-review`.

## Output

Report findings most severe first. Each one: `path:line`, the defect, a concrete failing
scenario (inputs and state, then wrong result), and the fix.

- **Blocker**: security hole, data loss, broken install or upgrade, wrong money maths, race.
- **Major**: missing test for a rule, missing server-side check, convention break with risk.
- **Minor**: naming, docs, readability. Keep these short and few.

End with a verdict: `Production ready`, `Ready after fixes` or `Not ready`, plus a list of
checks run and checks not run. Do not claim coverage numbers you did not measure.

## Fixing

Fix real findings only when the user asked for `--fix` or approved edits. Keep fixes minimal,
in scope, and re-run the affected checks. Never commit, push or merge unless asked.
