# NGO project and grant funding implementation

**Design approval:** requester approved the proposed defaults on 2026-11-03.
**Design:** [NGO-03 proposal and ADR-003, PR #6](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/6).
**Prerequisite:** [NGO-02 grant access control, PR #5](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/5).

## Behavior

The `ngo_projects` addon extends Odoo's `project.project` and the existing
`ngo.grant`. Donors remain Contacts. An attributed allocation connects one grant
to one project with a positive funding ceiling and eligibility period. Multiple
grants can fund a project, and one grant can fund several projects.

NGO projects require a normalized, company-unique code and explicit company from
draft. Activation requires meaningful description, dates, positive budget, an
active internal manager in that company, and approved funding from an active
grant. Partial funding is allowed and the funding gap remains visible. Standard
non-NGO projects retain their normal requirements.

Project states are draft, active, on hold, closed and cancelled. Allocation states
are draft, approved and cancelled. The allocation's approved amount reserves both
grant and project funding capacity. Grant closure and project archiving retain
funding history and totals. A project's final approved allocation cannot be
removed while the project is active/on hold; cancel the project first when
ending its funding. Closed/cancelled projects cannot receive new funding approvals.

The approved MVP uses matching grant/project companies and the company's currency.
Foreign-currency grant registry records remain supported, but cross-currency
allocations are rejected. Changing company currency with allocation history is
blocked. No FX, expense, commitment, actual-spending or detailed budget ledger is
implemented; totals describe funding ceilings rather than available cash.

## Permission and approval flow

| Role | Project and funding permissions |
|---|---|
| NGO Funding Viewer | Read NGO projects and approved allocations in enabled companies; no mutations |
| NGO Project Manager | Create/edit own draft NGO projects and allocations; perform permitted lifecycle actions on own projects |
| NGO Funding Approver | Manage NGO projects within company access; approve/cancel/amend allocations and reassign projects; inherits Grant Manager |

These groups reuse the grant viewer/manager roles from NGO-02. Membership in
standard Project alone does not confer NGO editing or funding approval. Funding
fields have field-level group restrictions, and allocations have no portal access.
Odoo 20 `ir.access` domains enforce company boundaries. Standard project privacy
continues to apply outside the additional NGO role permissions.

```mermaid
flowchart TD
    D[Manager saves draft allocation] --> A[Approver requests approval]
    A --> R{Role and company access allowed?}
    R -->|No| X[Reject]
    R -->|Yes| L[Lock affected grants, then projects, in ID order]
    L --> V{Dates, state, currency and funding totals valid?}
    V -->|No| X
    V -->|Yes| C[Record approval and reserve funding]
    C --> H[Retain approval history and update displayed totals]
```

Security and workflow guards apply to create/write, imports and public actions.
Client context defaults cannot create approved allocations or active NGO projects,
and cannot forge approval metadata. Allocation endpoints remain fixed after
creation. Approved financial fields require a reasoned amendment back to draft
and reapproval. Draft allocations with no approval history can be deleted;
approved/cancelled history and referenced parent records cannot be deleted.
NGO project copying requires a new code and copies no allocation commitments or
budget ceiling. Ordinary project users can create, edit and copy non-NGO projects
without receiving NGO roles or reading restricted funding fields.

The amendment dialog records its reason in chatter. Chatter is change history,
not an immutable audit ledger. Since expenses/commitments do not exist yet,
`_check_no_obligations()` is the explicit integration hook that future finance
addons must override before attaching obligations. It is called on approved
allocation cancellation/amendment. There is no claim of expense enforcement.

## Model and transaction examples

The funding relationship uses two `Many2one` endpoints and inverse `One2many`
fields, rather than a second editable many-to-many list:

```python
project_id = fields.Many2one(
    "project.project", required=True, ondelete="restrict", index=True,
    check_company=True,
)
grant_id = fields.Many2one(
    "ngo.grant", required=True, ondelete="restrict", index=True,
    check_company=True,
)
```

Every funding mutation locks grant rows before project rows, ordered by ID. It
also increments private parent revision fields. That update matters under
PostgreSQL repeatable read: a transaction waiting on changed capacity receives a
serialization failure and must retry with a fresh snapshot. Odoo retries request
transactions; standalone callers must retry the whole transaction as appropriate.
Parent amount/date changes use the same lock protocol and revalidate funding.

Invariant checks read all approved allocations through a private, scoped
privileged operation so hidden rows cannot free capacity. Displayed totals use
the caller's access. A grant total is rejected if project visibility would make
that total incomplete. Funding fields remain inaccessible to unprivileged users.

## Existing-database installation

Fresh databases need no ownership mapping. When grants already exist, prepare
and review an explicit grant-ID to company-ID mapping **before** installing
`ngo_projects`. The installation hook refuses incomplete or invalid mappings;
it never chooses ownership from the installer or current company.

In an administrator Odoo shell on the pre-feature database:

```python
import json

# Replace these illustrative IDs with the reviewed mapping for this database.
mapping = {12: 1, 13: 2}
env["ir.config_parameter"].sudo().set_str(
    "ngo_projects.grant_company_map", json.dumps(mapping)
)
env.cr.commit()
```

Then install the addon through Apps or the documented disposable-database CLI
flow. Take a normal database/filestore backup before upgrading persistent data.
The pre-init hook creates/backfills the ownership column before the new required
ORM field initializes. Existing grant identity, amount, donor, dates, and status
are preserved. Existing projects remain non-NGO until explicitly designated.

## Verification

Final fresh installation on Odoo `20.0-20261015` in disposable database `ngoimpl_final`
completed with exit 0 and `0 failed, 0 error(s) of 40 tests`. That is Odoo's
reported selected-suite count, including framework hooks; the new addon defines
31 named scenarios (28 functional/security scenarios and 3 concurrency scenarios).
Coverage includes co-funding, shared grants, exact/over-limit amounts, dates,
required fields, copies/archives, state and metadata bypass attempts, roles,
company/currency boundaries, explicit ownership backfill, forms, and independent
concurrent transactions for both grant/project capacity and grant reductions.

The concurrent tests use separate committed fixtures and real database cursors.
Only Odoo's test runner registry mutex is replaced during the two test workers;
production funding locks and repeatable-read behavior remain enabled. Test
fixtures are removed afterward.

An additional pre-feature database `ngoimpl_upgrade` was populated with a grant
and an ordinary project, then installed with a reviewed explicit ownership map.
The post-install probe verified unchanged grant ID, donor, amount and state,
correct company ownership, no unexpected allocations, and an unchanged non-NGO
project. The suite also tests refusal of missing mappings and successful backfill.

Ruff lint and format checks, Python compilation, repository validation, relative
documentation links, Makefile command expansion and staged whitespace checks
passed. Existing development containers/databases were not upgraded or restarted.

The final run built `ngoimpl-odoo:review` from the repository Dockerfile and ran
the baked addons without development source mounts, matching CI's packaging
approach. CI and Makefile test commands now install and test both NGO addons.
Only the disposable `ngoimpl` containers/volumes were removed after verification.
