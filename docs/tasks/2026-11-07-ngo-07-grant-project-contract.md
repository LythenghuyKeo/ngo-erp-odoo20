# NGO-07 — Finalize grant-to-project data contract

Issue: [#12](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/12).

## Scope and acceptance criteria

Documentation only. Review NGO-03, record native-model reuse, cardinality,
identifiers, owners, company scope, archive behavior, invalid cases and migration
considerations. Prepare a reviewable PR; final human team approval remains a gate.
The requester reconfirmed the NGO-03 MVP defaults on 2026-11-07 and will review
the PR and coordinate team approval. No ORM, ACL, manifest or test-code changes.

| Task | Owner | Acceptance evidence | Status |
|---|---|---|---|
| Inspect repository, dependency PRs and running Odoo source | Main agent / Explorer | Project fields, access domains and current grant limitations verified | Complete |
| Consolidate contract, ER diagram and review gates | Main agent / Planner | `docs/design/ngo-07-grant-project-contract.md` | Complete |
| Align predecessor decision and discovery links | Main agent / Planner | `docs/design/ngo-03-project-grant-design.md`, `docs/adr/0003-project-grant-allocation.md`, `docs/design/ngo-04-grant-budget-reporting.md`, `docs/architecture.md`, `docs/README.md` | Complete |
| Validate documentation and independent security review | Main agent + review agent | Quality/links checks passed; no actionable review findings | Complete |
| Human team sign-off | Requester coordinating grants/project/finance/security/platform owners | Recorded approval against contract version in PR | Pending |

## Decisions and evidence

Retain one donor per grant, extend native projects, and model co-funding only
through one attributed allocation per grant/project pair in the same company and
currency. The contract names accountable business and technical owners, protects
native Project/portal access boundaries, and defines archive/deletion retention.
It incorporates NGO-04's parent-update concurrency requirement and keeps explicit
company backfill and permission mapping as gates for later implementation.

Read the running Odoo `project_project.py`, manifest and `security/ir.access.csv`
without changing any database. The source SHA-256 matches NGO-03. Confirmed
computed company/currency behavior, native dates, existing identity fields and broad
native security that must not imply funding authority. GitHub metadata confirms
PR #6 and PR #54 merged, while PR #7 closed unmerged. No named team reviewers or
approval comments were returned for the NGO-03 PR; do not infer human sign-off.

## Verification

- Running-container source inspection — passed; exact findings and source hash
  recorded in the contract. No stack restart or database upgrade performed.
- `make quality RUFF=/tmp/ngo06-uv-cache/archive-v0/lhQKlhW3w7tcmQzR28dLc/bin/ruff`
  — passed with CI-pinned Ruff 0.13.0. Initial docs-check rejected the generated
  log's unfilled narrative; completed it and reran the full quality target successfully.
- `make devlog`, `make docs-check` and `git diff --check` — passed.
- `python3 /private/tmp/ngo07-check-links.py` — passed; relative file links in
  README and all documentation resolve.
- `make test` and `make test-update` — not run: documentation-only task; no changed
  addon or implemented allocation model. Future happy-path, invalid-input and
  real-user permission tests are specified in the contract, not claimed as run.
- Independent document/security review — complete; no actionable findings across
  the contract and related documents. Human team sign-off remains pending.

### Refresh after NGO-06 merged

During PR preparation, remote main advanced to `de7c69246c9821576e181803417d295228fe57e5`
by merging NGO-06 PR #56. The published NGO-07 branch preserves that commit's
tests, task record and daily log unchanged. A task-specific daily log was generated
and checked during preparation, then omitted from this documentation-only change
to preserve the already merged same-day narrative. This task record contains the
NGO-07 evidence; no code changed and no additional daily log is required.

## Security, migration and rollback

No role or data change. Cross-company funding stays forbidden in the proposed
MVP even for a multi-company user; shared donor contacts may span separate awards.
Existing grants need a reviewed company mapping before a later authorized upgrade.
The contract requires backup of database plus filestore and separate migration
execution approval. Reverting these docs has no database effect.

## Limitations and follow-up

Team approval, exact funding-role/self-approval mapping and per-database migration
mapping are not fabricated. The issue remains open for the requester-coordinated
team review. ORM implementation, consortium awards, installments and allocation
FX require separately reviewed work. NGO-06's local files remain untouched in
the original checkout; this task uses an isolated worktree branched from main.
