# NGO-03: Project and grant data model investigation

Issue: [NGO-03 / #3](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/3).
PR: [#6](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/6). Documentation only; no addon
code changes.

## Changes

- `docs/design/ngo-03-project-grant-design.md`: investigation evidence, cardinality comparison,
  relationship diagram, proposed fields on `project.project` and `ngo.grant`, the new
  `ngo.project.grant.allocation` model, funding totals, business rules, open decisions and the
  acceptance scenarios for the later implementation.
- `docs/adr/0003-project-grant-allocation.md`: the decision record (reuse Project, keep
  `res.partner` and `ngo.grant`, allocate grants through one attributed association).
- `README.md` and `docs/architecture.md`: links to the design and ADR from the documentation
  list and the deferred ADR-003 entry.

### Rework on 2026-11-04 after review

- Merged current `main`, which had moved the architecture document to `docs/architecture.md`;
  resolved the `README.md` link conflict.
- Moved the design from the `docs/` root into `docs/design/` and split the embedded ADR into
  `docs/adr/`, as `AGENTS.md` and `docs/README.md` require; fixed the relative links.
- Made the status consistent in the design, ADR and `docs/architecture.md`: MVP defaults
  accepted by the requester on 2026-11-03, PR #6 awaiting team review.
- Corrected the relationship diagram: a project's currency is computed from its company, not a
  stored currency link.
- Linked the NGO-04 design (PR #54), which introduces the budget-line model this design defers.
- Replaced the earlier implementation guide in this file with this task record. Its
  implementation order, file layout, illustrative code and coding prompt were superseded by
  `AGENTS.md` and by the implementation in PR #7; the acceptance scenarios remain in section 9
  of the design.

## Verification

- 2026-11-03: inspected the installed Odoo Community source in `odoo:20.0-20261015` (upstream
  commit `49529f0` per `release.py`). Installed `project` and the baseline `ngo_grants`
  together in a disposable Compose project and database (`ngo03_design`): exit 0,
  `0 failed, 0 error(s) of 6 tests`. The disposable containers and volumes were removed; the
  shared development stack was not touched. Details in sections 2 and 9 of the design.
- 2026-11-04: re-checked the design's Project claims against the same image (file SHA-256,
  field definitions, `date >= date_start` constraint, computed currency, folded stages,
  manifest dependencies, `models.Constraint`): all matched. `make quality`: passed (Ruff,
  format check, repository validator, compileall, docs check). `git diff --check`: clean.
  Relative links in all Markdown docs: 0 broken.
- Final review by one general-purpose reviewer agent: 5 findings (stale grant-access
  baseline, undated check claim, check results not stated here, wording, missing daily-log
  note); all fixed.
- `make test`: not run — no addon Python, XML, security or manifest file changed.

No daily log covers this branch: it changes no code (AGENTS.md requires a daily log on days
code changes), and a second 2026-11-04 log for the same developer would conflict with the
NGO-04 PR #54.

## Scope and limitations

Design only. The models and rules are proposals until PR #7 is reviewed and merged. Company
backfill for existing grants, consortium donors, multi-currency funding, installments and
category budgets remain open decisions (design section 8).
