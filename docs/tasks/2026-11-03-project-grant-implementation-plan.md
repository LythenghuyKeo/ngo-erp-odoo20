# Project and grant implementation guide

**Status:** Planned; application code has not been implemented by NGO-03.

Use this guide after the team accepts [the NGO-03 design and ADR-003](../NGO-03_PROJECT_GRANT_DESIGN.md).
It follows the task-record, flow, code-example, and coding-prompt format used for
[NGO-02 grant access control, PR #5](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/5).
Unlike that implementation record, the examples here describe future work.

## Should implementation start now?

The next step is to review PR #6 and record the accepted defaults in ADR-003.
The issue explicitly limits NGO-03 to investigation and design; database model
implementation follows approval. Once that design is accepted, create a separate
implementation issue and PR from the then-current `main`. Do not add application
code to the documentation PR.

Before coding, resolve the design's company ownership/backfill, co-funding,
currency, lifecycle, allocation-period, and approval-role decisions. If the team
rejects a proposed default, update the design before implementing it. Check the
status of PR #5 and reuse the actual grant groups and server checks present on
the implementation branch rather than recreating them.

## Intended result

- Keep `project.project` as the project record, `ngo.grant` as the award, and
  `res.partner` as the donor.
- Add NGO-specific fields and validation to existing projects without changing
  ordinary Odoo project behavior.
- Add one allocation model connecting each grant/project pair to its funding
  amount, eligibility period, company, currency, and approval state.
- Protect allocation approval and budget changes on the server, including
  imports and direct method calls.
- Show funded amounts and funding gaps without presenting them as actual
  spending balances.

The complete field definitions, transition rules, and funding formulas remain
in the design document. This guide provides an implementation order, not a
second competing specification.

## Proposed request flow

```mermaid
flowchart TD
    P[Create NGO project using standard Project] --> D[Enter code, company, dates, manager and budget]
    D --> A[Create draft allocation for a grant]
    A --> R[Request funding approval]
    R --> U{User authorized for company and funding?}
    U -->|No| X[Reject]
    U -->|Yes| L[Lock affected grant and project]
    L --> V{States, dates, currency and totals valid?}
    V -->|No| X
    V -->|Yes| S[Approve allocation and record approver]
    S --> T[Recompute funded amounts and funding gap]
    T --> C{Project activation requirements met?}
    C -->|No| F[Keep project in draft]
    C -->|Yes| M[Authorized manager activates project]
```

Approval, locking, validation, and state changes belong in one transaction.
The same invariant checks must run when a grant amount, project budget, or parent
date changes. UI buttons do not replace these checks.

## Implementation order

| Step | Work | Evidence required before continuing |
|---|---|---|
| 1. Confirm the baseline | Read accepted ADR, current models, grant security, Project source, and applicable repository guidance | Acceptance criteria mapped to files and test scenarios; clean branch from current `main` |
| 2. Add the addon boundary | Create `ngo_projects` with declared dependencies on `project`, `ngo_grants`, and other directly used addons | No circular dependency; no duplicate project or donor model |
| 3. Extend existing models | Add NGO scope/code/lifecycle/budget fields to Project; add grant company and allocation inverses | Ordinary project creation still works; company migration/backfill is reviewed and tested |
| 4. Add allocations | Define endpoints, monetary ceiling, dates, states, approval metadata, pair uniqueness, and tracked changes | Draft/approved/cancelled scenarios, duplicate rejection, restricted deletion and copy behavior pass |
| 5. Enforce invariants | Implement workflow guards, parent revalidation, company/currency matching, totals, and concurrency handling | Boundary and rejection tests pass, including two concurrent approvals |
| 6. Add permissions and views | Reuse compatible grant roles; add approved funding permissions, record/field rules, menus and forms | Role/company/portal tests pass; hidden funding information cannot leak through computed totals |
| 7. Verify installation and upgrade | Run repository checks and Docker/Odoo tests against disposable databases | Fresh install and upgrade from existing grants/projects both pass |
| 8. Document the delivered change | Replace planned claims with actual behavior, changed files, test evidence and remaining limitations | Implementation PR is reviewable and linked to the accepted design |

## Proposed file layout

```text
addons/ngo_projects/
  __init__.py
  __manifest__.py
  models/
    __init__.py
    project_project.py          # Extend project.project
    ngo_grant.py                # Extend ngo.grant for this integration
    project_grant_allocation.py # New attributed funding relationship
  security/
    project_grant_security.xml
    ir.access.csv               # Follow the installed Odoo 20 access format
  views/
    project_views.xml
    grant_views.xml
    allocation_views.xml
  tests/
    __init__.py
    test_project.py
    test_allocation.py
    test_security.py
```

Add domain rules, data files, and upgrade scripts only where the chosen
implementation needs them. Existing grant ownership may require a coordinated
change in `ngo_grants`; place that field/migration in the owning addon when the
approved company design requires it. Do not silently assign historical records
to the current user's company.

## Illustrative model examples

These excerpts show inheritance and relationship direction only. They are not
installable implementation: the remaining design fields, security, constraints,
workflow guards, totals, locking, migration, and tests are intentionally absent.

```python
from odoo import fields, models


class ProjectProject(models.Model):
    _inherit = "project.project"

    is_ngo_project = fields.Boolean(default=False)
    ngo_code = fields.Char(index=True, copy=False)
    ngo_allocation_ids = fields.One2many(
        "ngo.project.grant.allocation", "project_id", copy=False
    )


class NgoGrant(models.Model):
    _inherit = "ngo.grant"

    allocation_ids = fields.One2many(
        "ngo.project.grant.allocation", "grant_id", copy=False
    )


class ProjectGrantAllocation(models.Model):
    _name = "ngo.project.grant.allocation"
    _description = "Project Grant Funding Allocation"
    _inherit = ["mail.thread"]

    project_id = fields.Many2one(
        "project.project", required=True, ondelete="restrict", index=True
    )
    grant_id = fields.Many2one(
        "ngo.grant", required=True, ondelete="restrict", index=True
    )
    currency_id = fields.Many2one(
        related="grant_id.currency_id", readonly=True
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
```

Do not add an editable `Many2many` alongside these allocations. Otherwise the
membership list and funding rows can disagree. Reuse `date_start`, `date`,
`name`, `description`, and `user_id` from standard Project.

## Verification checklist for the implementation PR

- [ ] Existing non-NGO projects and baseline grants still behave as expected.
- [ ] NGO required fields, normalized code uniqueness, dates and lifecycle are enforced server-side.
- [ ] A project can receive multiple grants and one grant can fund multiple projects.
- [ ] Duplicate pairs, nonpositive amounts, invalid periods, mismatched companies/currencies and over-allocation are rejected.
- [ ] Exact-ceiling amounts succeed; project/grant reductions revalidate approved funding.
- [ ] Concurrent approvals cannot exceed a grant or project ceiling.
- [ ] Viewers, managers, approvers, users without roles, other companies and portal users have the agreed access.
- [ ] Direct writes/imports cannot bypass transition checks or supply approval metadata.
- [ ] Archiving retains totals; copying/templates omit funding; history cannot be deleted.
- [ ] Existing records have an explicit tested company backfill; install and upgrade both pass.
- [ ] Applicable Ruff checks, repository validation and `git diff --check` pass.
- [ ] Docker/Odoo tests run in disposable databases; evidence states exactly what passed or could not run.

## Reusable coding prompt after design approval

```text
Implement the approved NGO project/grant design in this repository.

Authoritative design:
- docs/NGO-03_PROJECT_GRANT_DESIGN.md, including accepted ADR-003 decisions.
Implementation guide:
- docs/tasks/2026-11-03-project-grant-implementation-plan.md.

Before editing, verify that the design is accepted and resolve any decision that
blocks this implementation. Read applicable AGENTS.md and repository guidance,
inspect current main and existing grant-access work, then create a clean branch
named feat/ngo-project-grant-allocation. Preserve unrelated local changes.

Reuse project.project, ngo.grant, res.partner and standard analytic links.
Implement the approved field, workflow, funding, company, currency, retention
and security rules. Do not introduce a duplicate NGO project model, editable
parallel many-to-many link, or unapproved expense/accounting functionality.

Map each acceptance criterion to meaningful tests. Include direct-write/import
security, parent revalidation, concurrency and existing-data upgrade scenarios.
Do not claim aggregate budget checks are concurrency-safe without testing them.

Run applicable repository checks and Docker/Odoo install, upgrade and test flows
using disposable databases. Add a dated implementation record describing actual
behavior, authorization flow, representative code and verification evidence.
Create a separate implementation PR linked to the accepted design and report
checks passed, limitations, and unresolved blockers accurately.
```

## Verification of this guide

This change adds documentation only. Its links, Markdown fences and whitespace
were checked. The Docker results in the design record verify the baseline
Project/Grants installation; they do not verify the future allocation code.
