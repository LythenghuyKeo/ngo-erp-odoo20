# NGO-07: Grant-to-project data contract

**Version:** 1.0, review candidate, 2026-11-07.
**Status:** NGO-03 MVP relationship defaults reconfirmed by the requester on
2026-11-07. Final team sign-off pending; the requester will review the PR and
coordinate approval. This document does not authorize ORM implementation.
**Issue:** [NGO-07 / #12](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/12).
**Baseline:** main at `1f60f2666edffa209b5583c9cb4bc9fff0dedc96`.
**Predecessors:** [NGO-03 investigation](ngo-03-project-grant-design.md),
[ADR-0003](../adr/0003-project-grant-allocation.md), and
[NGO-04 finance requirements](ngo-04-grant-budget-reporting.md).

## Current phased implementation amendment

On 2026-11-08 the requester authorized [NGO-11](ngo-11-project-registry.md) to
implement full allocations, keep historical grant companies unassigned until a
manager assigns them before linking, and defer project activation. The requester
also approved separate NGO Project Viewer/Manager and Funding Approver roles,
with funding self-approval permitted for users holding that authority. This later
instruction authorizes that implementation scope; it does not invent historical
team sign-off or authorize a persistent migration. The original contract below
remains the reference for the remaining lifecycle and finance work.

## 1. Decision and scope

Retain one donor per grant. Extend native `project.project` through `_inherit`;
keep `res.partner` as the donor identity and `ngo.grant` as the award. The future
`ngo_projects` addon depends on `project` and `ngo_grants`, extends their models,
and owns `ngo.project.grant.allocation`. No dependency points back from grants to
projects. A new persistent allocation is justified because its amount, eligibility
window and approval history belong to the funding relationship itself.

| Option reviewed | Decision and reason |
|---|---|
| Extend native `project.project` | Selected: preserves tasks, users, stages, milestones, analytics and native identity |
| New `ngo.project` or `ngo.donor` | Rejected: duplicates existing entities and their security/integrations |
| One grant per project | Rejected: prevents co-funding |
| One project per grant | Rejected: prevents an award funding several projects |
| Editable plain many-to-many | Rejected: cannot own financial amounts, periods or approval metadata |
| Explicit allocation with two required Many2one endpoints | Selected: traceable attributed funding, unique per pair |

Only the documented relationship defaults have requester approval. Detailed
implementation permissions and migration execution still need the gates in
section 9. No Python, XML, ACL, manifest, schema, or production-data change is
part of this documentation work.

## 2. Cardinality and identity

| Relationship | Cardinality and meaning |
|---|---|
| Donor → grants | Donor has zero or many grants; a grant has exactly one legal donor |
| Grant → allocations | Grant has zero or many allocations, each with exactly one grant |
| NGO project → allocations | Project has zero or many allocations, each with exactly one project |
| Grant ↔ NGO project | Business many-to-many solely through allocations; one cumulative ceiling and eligibility window per pair, across all states |
| Company → grant / NGO project | Exactly one explicit company on each parent; allocation belongs to their common company |
| Project → donors | Derived through allocation → grant → donor; no editable donor list |

```mermaid
erDiagram
    res_partner ||--o{ ngo_grant : legal_donor
    res_company ||--o{ ngo_grant : owns
    res_company ||--o{ project_project : owns_NGO_projects
    res_currency ||--o{ res_company : company_currency
    res_currency ||--o{ ngo_grant : award_currency
    ngo_grant ||--o{ ngo_project_grant_allocation : funds
    project_project ||--o{ ngo_project_grant_allocation : receives
    res_users o|--o{ project_project : manages
    ngo_project_grant_allocation {
        int id PK
        int grant_id FK
        int project_id FK
        decimal amount
        date date_start
        date date_end
        string state
        int approved_by FK
        datetime approved_on
    }
```

Underscores map to dotted Odoo model names. The project entity here represents
the NGO subset of native projects. Project currency is computed from company;
there is no independent editable project currency link. A manager is optional
in draft and required before activation. The diagram's new company/grant and
allocation links are future schema, not current ORM behavior.

Use Odoo record IDs for internal references and external IDs for repeatable imports;
never join by names. Project business identifier is `ngo_code`: trim surrounding
whitespace and uppercase before validation; reject empty codes. Require it for
every NGO project, including draft. Enforce database uniqueness of normalized
`(company_id, ngo_code)`, including archived projects. Do not introduce a new
character whitelist or automatic numbering in this contract. Non-NGO projects
keep a null NGO code and unchanged standard behavior.

Changing a project's display name does not change its identity. Codes are not
foreign keys; business code corrections must be tracked and retain record IDs.
New project copies need a new code before save; copies/templates have no
allocations and start in draft. Copy operations must accept a supplied code
rather than temporarily saving an invalid NGO record. Grant identity remains
its record ID; a unique grant `code` is NGO-04 decision D9 and requires its own
approved backfill. Customer `project.partner_id` retains its native meaning.
Consortium donors, installments and allocation versions are excluded from MVP;
they require a reviewed contract amendment before altering cardinality or keys.

## 3. Data ownership and minimum fields

Owners below are accountable team roles, not automatically assigned Odoo groups
or named GitHub reviewers. The requester coordinates who fills each role.

| Entity / fields | Business owner | Technical owner and target invariants |
|---|---|---|
| Donor: existing contact identity, `is_donor`, `donor_status` | Grants lead | `ngo_grants` partner extension; reuse contact ID, preserve merge/history safeguards |
| Grant: donor, amount, currency, dates, existing state | Grants lead | `ngo_grants`; one donor, positive finite award, valid date order |
| Grant company and allocation integration | Grants lead + finance | Future `ngo_projects` grant extension; reviewed company mapping, inverse `allocation_ids`, restricted totals |
| NGO project: `is_ngo_project`, `ngo_code`, `ngo_state`, `ngo_budget_amount` | Project lead | Future `ngo_projects` extends `project.project`; NGO requirements conditional |
| Native project fields: `name`, `description`, `user_id`, `date_start`, `date`, `company_id`, computed `currency_id`, `active`, `account_id` | Project lead | Odoo Project retained; no duplicate dates, manager, currency or analytic dimension |
| Allocation: `grant_id`, `project_id`, `amount`, `date_start`, `date_end`, `state`, `approved_by`, `approved_on` | Finance funding approver | Future `ngo_projects`; positive finite amount, restricted endpoints, unique grant/project pair |
| Allocation company/currency | Finance | Read-only derived values: project company and grant currency, validated against both parents |
| Capacity and aggregate validation | Finance + security owner | One authorized server path; complete totals, currency rounding and concurrent-update protection |
| Categories, budget lines, commitments and actuals | Finance + reporting owner | NGO-04 follow-up scope; consume allocation identity without duplicating the relationship |

Allocation endpoints use restricted deletion. Approval metadata is set by the
server, not supplied through imports or RPC. Use standard create/write metadata
and tracked approval, amendment and cancellation reasons. Chatter is change
history, not an immutable audit ledger. Reapproval must retain earlier events;
updating the latest approval fields alone is insufficient for traceability.

## 4. Company, currency and permissions

Every NGO grant and project must have an explicit company; companyless NGO
parents are invalid. Allocation company must equal both parent companies, even
when the actor is allowed in both. A company switch or shared-company record
cannot bypass this rule. Native companyless non-NGO projects remain supported.

A donor contact may be shared (`company_id` unset) or belong to the grant's
company. A donor owned by another company is rejected. One shared donor can fund
separate awards in several companies, but no allocation crosses companies.
Changes to donor company, project analytic-account company or native computed
company dependencies must revalidate existing links. Do not assign a company to
a shared contact just to backfill grants.

Require `grant.currency_id == project.currency_id == company.currency_id` for
MVP allocations, including drafts. Foreign-currency grants remain valid registry
records without allocations. NGO-04 source-document FX rules do not relax this
allocation restriction. No mixed-currency aggregation or silent conversion.
Use Odoo currency rounding/comparison rather than binary-float equality for money.
Company-currency changes cannot silently redenominate existing funding; require
a separately reviewed finance migration before changing it where allocations exist.

Require Odoo company consistency checks plus company access domains on grants,
NGO project extensions and allocations. Native Project allows standard managers
broad CRUD, and some projects are visible to internal users or portal
collaborators. Adding a narrower group rule alone must not leave a broader
native grant of access effective. Test the combined Odoo 20 `ir.access` policy.

Proposed minimum permissions for team/security sign-off: existing Grant Viewers
read funding only within permitted company/project scope; assigned project
managers may prepare draft project/allocation data; a dedicated funding approver
may approve, amend or cancel funding in the permitted company. Native project
membership or Project Administrator alone grants no financial authority. Existing
Grant Manager access does not implicitly become allocation-approval authority.
The exact group mapping and self-approval policy must be approved before security
implementation. No broad internal-user funding CRUD and no portal funding access.

Protect allocation rows, grant links, donor fields, computed totals, search/group
results, exports and tracked messages. Do not publish restricted financial values
into native portal-visible fields or chatter. Odoo field readonly flags and view
domains are not authorization. Imports, direct writes, public actions and native
project copy/archive/company-change paths must enforce the same server rules.
Reuse existing grant/donor role helpers for their existing operations. Capacity
checks include all approved rows through a narrow authorized computation without
returning hidden amounts; user-filtered totals cannot establish financial capacity.

## 5. Funding, lifecycle and retention

Draft parents may have no funding. Project activation requires a nonblank name,
meaningful description, active internal manager allowed in its company, both
dates, positive budget and at least one approved allocation from an active grant.
Partially funded projects are allowed. An allocation's inclusive window must fit
both project and grant periods; all dates must exist before approval. Projects may
span sequential grants; they need not fit wholly inside each award period.

Approved allocation totals cannot exceed either the grant award or project
budget. Draft/cancelled rows do not reserve capacity. Totals are funding ceilings,
not cash received or spendable balances. NGO-03's lifecycle remains authoritative:
project draft/active/on-hold/closed/cancelled and allocation draft/approved/cancelled.
Native stages and health updates cannot bypass the controlled lifecycle.

Freeze approved allocation endpoints/financial fields. Freeze grant donor,
currency and company after first approval; project company and NGO flag cannot
change once any allocation exists. Parent date, amount and relevant state edits
must revalidate linked funding. Unused amendments need a reason, controlled return
to draft and reapproval. Block reduction/cancellation against downstream obligations
or approved category budgets until their approved adjustment policy can preserve
them. Reuse a cancelled pair through its controlled draft transition, not a new row.

Use NGO-04's shared concurrency protocol: lock grant, project, allocation and
later budget rows in that order, each by ID; update each parent whose aggregate
is validated so stale repeatable-read snapshots trigger a whole-request retry.
Flush/invalidate and recompute complete totals within the same transaction.
A row lock without updating the validated parent is insufficient. Verify the
protocol with independent transactions during implementation; no manual commits
inside business methods.

| Operation | Retention contract |
|---|---|
| Archive donor or make donor inactive | Keep existing awards and allocations; reject new donor assignment to an inactive/archived donor |
| Archive NGO project | Preserve code, endpoints, approvals and totals; prevent new allocation approval while archived; no automatic capacity release |
| Restore NGO project | Restore visibility only; keep lifecycle and allocations; no automatic approval/reopening |
| Close grant or project | Retain all approved funding totals/history; no cascade to related lifecycle states |
| Archive grant | Current grant model has no `active` field; closure is available. Any later archive feature must preserve links and totals under this same contract |
| Delete parents | Existing grant ACL already denies deletion; restrict project/donor deletion when referenced, including archived references |
| Delete allocation | Only authorized deletion of never-approved draft rows; retain previously approved and cancelled history even if later returned to draft |
| Copy or template project | New identity/code and draft lifecycle; no carried funding, approvals or totals |

Aggregation must include archived related parents, not rely on the default active
filter. Cancellation of the last approved allocation on an active/on-hold project
is rejected unless the project is cancelled in the same controlled operation.
Closing a grant does not erase an existing allocation; NGO-04 separately blocks
new spending from non-active grants.

## 6. Acceptance cases for later implementation

These are reviewed contract scenarios, not automated tests delivered by this PR.
The allocation model does not yet exist on this branch. All rejection cases must
raise the appropriate Odoo error and leave records unchanged.

| Case | Expected result |
|---|---|
| One donor, grant and NGO project; approve within both ceilings/windows | Allocation approved with server-written approver/time |
| Two grants fund one project; one grant funds two projects | Allowed within each ceiling; trace every project amount to grant and donor |
| Company A and B use the same project code | Allowed; same normalized code twice in A, even archived, rejected |
| Ordinary project without NGO code/company/budget | Native behavior preserved; cannot receive NGO allocations |
| Same-day valid eligibility window | Allowed; missing, reversed or out-of-parent window rejected before approval |
| Duplicate grant/project pair, even cancelled | Rejected; guarded reuse retains history |
| Cross-company endpoints or companyless NGO parent | Rejected even for multi-company actors or imports |
| Shared donor versus donor belonging to another company | Shared allowed; other-company donor rejected |
| Different award and company currencies | Grant registry allowed; allocation rejected; no silent FX |
| Exact capacity, over-capacity, concurrent approvals/reductions | Exact rounded ceiling allowed; excess rejected; concurrent commits never exceed capacity |
| Viewer, no-role, native project admin or portal actor calls approval directly | Denied without mutation unless separately granted the approved funding role |
| Client supplies approved state/approver or changes locked endpoints | Rejected through create/write as well as public actions |
| Archived project, archived donor, parent amount/date/company edits | Retain history; reject new ineligible funding and invalidating edits |
| Approved row returned to draft, then deletion attempted | Rejected; earlier approval remains traceable |
| Closed/cancelled parent or native folded-stage/health update | No hidden approval/reopening or funding-release bypass |
| Report/export/search/chatter by user lacking funding rights | No disclosure of restricted rows, links or aggregates |

## 7. Migration and rollback contract

No migration runs in this PR. Before the later schema upgrade, grants lead,
finance and platform must approve an explicit per-database mapping of every
existing grant ID to company. Preserve grant and donor IDs; never use the
installer's current company as historical evidence. Unmapped/conflicting rows
block the upgrade. Inventory linked donors' company compatibility and currency;
foreign-currency awards remain unallocated. Review contact merges so approved
award identity changes cannot bypass the future donor-freeze rule.

Keep existing standard projects non-NGO by default. Opt-in conversion requires
reviewed company, normalized unique code, owner, periods and budget. Do not infer
funding from a customer's contact, project name or analytic account. No allocations
are synthesized from matching names; any imported historic relationship requires
an approved mapping and explicit provenance, without fabricated approval metadata.

The implementation plan must stage nullable company addition, reviewed backfill
and required/company-integrity enforcement safely within a rehearsed upgrade.
Do not activate restrictive access policies halfway through an incomplete mapping.
Audit donor/company changes and the native Project company computation as well
as direct field writes. Install on a fresh disposable database and test upgrade
with existing grants, shared/company contacts and ordinary projects. Compare IDs,
record counts, references and financial totals before/after; test repeatability
and restored access with real non-admin users.

Back up database and filestore together before any authorized persistent upgrade.
Migration execution requires separate explicit authorization. If a future upgrade
fails, restore the matching backup with the compatible code version; a code revert
alone is not a schema/data rollback. Never delete allocations/history to make an
upgrade pass. Reverting this documentation-only PR has no database effect.

## 8. Verification evidence and current limitations

On 2026-11-07, inspected the running `odoo:20.0-20261015` source. Project model
SHA-256 remains `5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517`,
matching NGO-03. Confirmed native manager/customer/date/company/currency/analytic
fields, inclusive date constraint, computed company dependencies, computed
currency fallback, and Project's broad manager, employee/portal and company
access domains. NGO projects must explicitly supply company because native
Project supports companyless records. Native date writes may normalize both
dates; validate the final persisted pair in the future extension.

Current repository grants have one donor, active-donor assignment checks, Viewer
read/Manager create-read-write ACLs and server action role checks. They have no
company, allocation, grant archive or unique grant-code field. Direct state writes
are not a protected grant transition boundary for managers. These limitations
remain unchanged here. PR #6 merged the NGO-03 design; PR #7 closed unmerged;
PR #54 merged the NGO-04 requirements, not an implementation. Do not treat merged
design documentation as implemented controls.

Commands/results for this task are recorded in the
[NGO-07 task record](../tasks/2026-11-07-ngo-07-grant-project-contract.md).

## 9. Approval and amendment gates

| Gate | Accountable owner | Evidence / status |
|---|---|---|
| Retain one donor, explicit co-funding allocations and same-company/currency MVP | Requester | Reconfirmed in this chat on 2026-11-07 |
| Technical and security document review | Independent review agent | Completed 2026-11-07; no actionable findings across all eight changed documents; does not substitute for team approval |
| Relationship, identifiers, archive and traceability contract | Grants lead + project lead | Team sign-off pending, coordinated by requester in this PR |
| Company/currency rules, financial invariants and migration approach | Finance + platform lead | Team sign-off pending; actual company mapping remains a per-database migration prerequisite |
| Exact role mapping and self-approval policy | Finance + security owner | Pending before security/model implementation; deny unapproved financial authority by default |
| ORM implementation readiness | Tech lead | Requires recorded team contract sign-off and approved permission mapping; implementation has not started here |

The requester will review the PR and coordinate the team's decision. Record
approval with reviewer identity, date and contract version in the PR, then update
this status. No human reviewer is invented or automatically assigned. Keep #12
open until the required team review is recorded. A departure from this version's
cardinality, uniqueness, company, currency, retention or authority rules needs a
reviewed amendment to this contract and ADR-0003 before implementation.
