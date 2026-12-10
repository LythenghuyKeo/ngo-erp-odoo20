# NGO-07: Grant-to-project data contract

**Version:** 1.0, 2026-11-07.
**Status:** Relationship defaults approved by the requester. Team sign-off pending (section 8).
**Issue:** [NGO-07 / #12](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/12).
**Related:** [NGO-03](ngo-03-project-grant-design.md),
[ADR-0003](../adr/0003-project-grant-allocation.md),
[NGO-04](ngo-04-grant-budget-reporting.md).

On 2026-11-08 the requester authorized [NGO-11](ngo-11-project-registry.md) to build full
allocations, leave historical grants without a company until a manager assigns one, and
defer project activation. This is not a migration approval. This contract remains the
reference for the rest of the lifecycle and finance work.

## 1. Decision

Keep one donor per grant. Extend native `project.project` with `_inherit`. `res.partner`
is the donor, `ngo.grant` is the award. The `ngo_projects` addon depends on `project` and
`ngo_grants` and owns `ngo.project.grant.allocation`. Grants never depend on projects.
The allocation is a real record because the amount, eligibility window and approval
history belong to the funding link.

| Option | Decision and reason |
|---|---|
| Extend native `project.project` | Selected. Keeps tasks, users, stages, analytics |
| New `ngo.project` or `ngo.donor` | Rejected. Duplicates existing entities and security |
| One grant per project, or one project per grant | Rejected. Blocks co-funding or multi-project awards |
| Plain many-to-many | Rejected. Cannot hold amounts, periods or approval data |
| Allocation with two required Many2one links | Selected. Traceable, unique per pair |

## 2. Cardinality and identity

- A donor has many grants. A grant has exactly one donor.
- Grants and NGO projects are many-to-many only through allocations. There is one
  cumulative ceiling and window per pair, in all states.
- Each grant and NGO project has one explicit company. The allocation uses their common company.
- A project's donors are derived (allocation, grant, donor). There is no editable donor list.
- Project currency is computed from company. A manager is optional in draft and required
  before activation.

Identity rules:

- Use record IDs for references and external IDs for imports. Never join by name.
- `ngo_code` is trimmed, uppercased, required (drafts too) and never empty. `(company_id,
  ngo_code)` is unique, archived projects included. No character whitelist or auto-numbering.
  Non-NGO projects keep a null code.
- Code corrections are tracked and keep the record ID.
- A copy needs a new code before save, starts in draft, and has no allocations. Copy must
  accept a supplied code instead of saving an invalid record first.
- A grant is identified by record ID. A unique grant `code` is NGO-04 decision D9 and
  needs its own approved backfill.
- Out of MVP: consortium donors, installments, allocation versions. Each needs a reviewed
  amendment first.

## 3. Fields and ownership

Owners are team roles, not Odoo groups.

| Entity and fields | Business owner | Rules |
|---|---|---|
| Donor: `is_donor`, `donor_status` on the contact | Grants lead | Reuse contact ID. Keep merge and history safeguards |
| Grant: donor, amount, currency, dates, state | Grants lead | One donor, positive finite amount, valid dates |
| Grant company, `allocation_ids`, totals | Grants lead, finance | `ngo_projects` extension. Reviewed company mapping. Restricted totals |
| NGO project: `is_ngo_project`, `ngo_code`, `ngo_state`, `ngo_budget_amount` | Project lead | Extends `project.project`. NGO rules apply only to NGO projects |
| Native: `name`, `description`, `user_id`, `date_start`, `date`, `company_id`, `currency_id`, `active`, `account_id` | Project lead | Reuse. No duplicate dates, manager, currency or analytic field |
| Allocation: `grant_id`, `project_id`, `amount`, `date_start`, `date_end`, `state`, `approved_by`, `approved_on` | Funding approver | Positive finite amount, restricted endpoints, unique pair. Company and currency are read-only, derived from the parents |
| Capacity and totals | Finance, security owner | One authorized server path. Currency rounding. Concurrency protection |
| Categories, budget lines, commitments, actuals | Finance, reporting owner | NGO-04 follow-up. Reuse allocation identity |

Allocation endpoints use restricted deletion. The server sets approval data, never imports
or RPC. Approval, amendment and cancellation reasons are tracked. Chatter is not an
immutable audit ledger, so reapproval must keep earlier events, not only the latest fields.

## 4. Company, currency and permissions

**Company.** Every NGO grant and project needs an explicit company. The allocation company
must equal both parent companies, even for users who can access both. Native companyless
non-NGO projects keep working. A donor may be shared (no company) or belong to the grant's
company. A donor of another company is rejected. One shared donor can fund awards in
several companies, but no allocation crosses companies. Changes to donor company, analytic
account company or native company dependencies must revalidate links. Do not give a
shared contact a company just to backfill grants.

**Currency.** For MVP, grant, project and company currency must match, drafts included.
Foreign-currency grants stay valid but get no allocations. NGO-04 FX rules do not relax
this. No mixed-currency sums, no silent conversion. Use Odoo currency rounding, not float
equality. Changing a company currency where allocations exist needs a reviewed finance
migration.

**Access.** Use company checks and company access domains on grants, NGO projects and
allocations. Native Project gives managers broad CRUD, and some projects are visible to
internal users or portal collaborators. A narrower group rule must not leave that broader
native access in force. Test the combined Odoo 20 `ir.access` policy.

Proposed permissions (pending sign-off):

- Grant Viewers read funding in their company and project scope.
- Assigned project managers prepare draft projects and allocations.
- A dedicated funding approver approves, amends or cancels funding in their company.
- Project membership or Project Administrator gives no financial authority. Grant Manager
  does not imply allocation approval.
- No broad internal-user funding CRUD. No portal access.

The group mapping and self-approval policy need approval before security work.

Protect allocation rows, grant links, donor fields, totals, search and group results,
exports and tracked messages. Put no restricted values in portal-visible fields or chatter.
Readonly flags and view domains are not authorization. Imports, direct writes, public
actions and native copy, archive and company-change paths must enforce the same server
rules. Reuse the existing grant and donor role helpers. Capacity checks must count all
approved rows through a narrow authorized computation that does not return hidden amounts.

## 5. Funding, lifecycle and retention

Draft parents may have no funding. Activating a project needs a name, a meaningful
description, an active internal manager allowed in the company, both dates, a positive
budget, and at least one approved allocation from an active grant. Partial funding is
allowed.

An allocation's inclusive window must fit inside both the project and grant periods, and
all dates must exist before approval. A project may span sequential grants. Approved totals
cannot exceed the grant award or the project budget. Draft and cancelled rows reserve
nothing. Totals are ceilings, not cash or spendable balances. Lifecycles follow NGO-03:
project draft, active, on hold, closed, cancelled; allocation draft, approved, cancelled.
Native stages and health updates cannot bypass them.

Freezes and revalidation:

- Approved allocation endpoints and financial fields are frozen.
- Grant donor, currency and company are frozen after first approval. Project company and
  NGO flag cannot change once any allocation exists.
- Parent date, amount and state edits revalidate linked funding.
- Amending approved funding needs a reason, a controlled return to draft, and reapproval.
- Reductions and cancellations are blocked against downstream obligations or approved
  category budgets until an approved adjustment policy exists.
- Reuse a cancelled pair through its controlled draft transition, not a new row.
- Cancelling the last approved allocation of an active or on-hold project is rejected
  unless the project is cancelled in the same operation.

**Concurrency** follows the NGO-04 protocol. Lock grant, project, allocation and later
budget rows in that order, each by ID. Update every parent whose aggregate is validated,
so a stale repeatable-read snapshot forces a whole-request retry. A row lock without that
update is not enough. Flush, invalidate and recompute complete totals in the same
transaction, with no manual commits. Test with independent transactions.

| Operation | Rule |
|---|---|
| Archive donor or set inactive | Keep awards and allocations. Reject new assignment to it |
| Archive NGO project | Keep code, links, approvals, totals. No new approval. No automatic capacity release |
| Restore NGO project | Visibility only |
| Close grant or project | Keep approved totals and history. No cascade. NGO-04 blocks new spending from non-active grants |
| Archive grant | No `active` field today. Any later archive keeps links and totals |
| Delete parents | Grant ACL already denies it. Restrict project and donor deletion when referenced, archived included |
| Delete allocation | Only never-approved drafts. Keep approved and cancelled history |
| Copy or template project | New code, draft, no funding or approvals |

Aggregation must include archived related parents.

## 6. Acceptance cases

Scenarios for later tests. The allocation model does not exist yet. Every rejection must
raise the right Odoo error and leave records unchanged.

| Case | Expected result |
|---|---|
| Approve within both ceilings and windows | Approved, with server-written approver and time |
| Two grants fund one project, or one grant funds two projects | Allowed within each ceiling. Every amount traces to grant and donor |
| Same code in companies A and B | Allowed. Same normalized code twice in A, archived or not, rejected |
| Duplicate grant/project pair, even cancelled | Rejected. Guarded reuse keeps history |
| Cross-company endpoints or companyless NGO parent | Rejected, also for multi-company users and imports |
| Exact capacity, over capacity, concurrent approvals | Exact rounded ceiling allowed. Excess rejected. Concurrent commits never exceed capacity |
| Viewer, no-role, native admin or portal user calls approval | Denied, no change |
| Client sets approved state or approver, or changes locked endpoints | Rejected on create, write and actions |
| Archived project or donor; parent amount, date or company edits | History kept. New ineligible funding and invalidating edits rejected |
| Approved row returned to draft, then deleted | Rejected. Earlier approval stays traceable |
| Report, export, search or chatter by a user without funding rights | No restricted rows, links or totals |

## 7. Migration and rollback

No migration runs under this contract. Before the schema upgrade, grants lead, finance
and platform must approve a per-database mapping of every grant ID to a company. Keep
grant and donor IDs. Never use the installer's company as history. Unmapped or
conflicting rows block the upgrade. Check linked donors' company and currency. Foreign-
currency awards stay unallocated. Review contact merges so approved award identity cannot
change around the donor freeze.

Existing projects stay non-NGO. Opt-in conversion needs a reviewed company, unique code,
owner, periods and budget. Do not infer funding from a customer, project name or analytic
account. Any imported historic link needs an approved mapping and explicit provenance,
with no invented approval data.

Stage the upgrade: add nullable company, run the reviewed backfill, then enforce company
integrity. Do not enable restrictive access halfway through the mapping. Audit donor and
company changes and the native Project company computation, not only direct writes. Test a
fresh install and an upgrade with existing grants, shared and company contacts and
ordinary projects. Compare IDs, counts, references and totals before and after, check
repeatability, and test access with real non-admin users.

Back up database and filestore together before any persistent upgrade, which needs
separate explicit approval. On failure, restore the matching backup with the compatible
code. A code revert alone is not a data rollback. Never delete allocations or history to
make an upgrade pass.

## 8. Verification, limitations and approval

On 2026-11-07 the running `odoo:20.0-20261015` source was inspected. The Project model
SHA-256 is `5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517`, same as
NGO-03. NGO projects must set company explicitly because native Project allows none.
Native date writes may normalize both dates, so validate the final saved pair.

Current limits: grants have no company, allocation, archive or unique code field, and
managers can still write state directly. Merged design docs (NGO-03, NGO-04) are not
implemented controls.

| Gate | Owner | Status |
|---|---|---|
| One donor, explicit co-funding allocations, same company and currency | Requester | Reconfirmed 2026-11-07 |
| Relationship, identifiers, archive, traceability | Grants lead, project lead | Pending |
| Company and currency rules, financial invariants, migration | Finance, platform lead | Pending. Company mapping is a per-database prerequisite |
| Role mapping and self-approval policy | Finance, security owner | Pending. Deny unapproved authority by default |
| ORM implementation readiness | Tech lead | Needs recorded sign-off and approved permissions |

Record approval with reviewer, date and contract version in the PR, then update this
status. Keep #12 open until then. Any change to cardinality, uniqueness, company,
currency, retention or authority rules needs a reviewed amendment to this contract and
ADR-0003 first.
