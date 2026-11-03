# NGO-03: Project, donor, grant, and budget design

**Status:** Accepted by the requester on 2026-11-03. Implementation proceeds in a separate PR; this PR remains documentation only.
**Date:** 2026-11-03
**Issue:** [NGO-03 / #3](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/3)
**Baseline:** `main` at `867a86197f1089d5a1f78449e823f6be08a986fe`.
**Decision record:** ADR-003 below, refining the deferred decision in [architecture.md](../architecture.md#10-deferred-architecture-decisions-record-as-adrs).

## 1. Recommendation and scope

Extend Odoo's `project.project` in a future `ngo_projects` addon. Keep donors as
`res.partner` and awards as the existing `ngo.grant`. Represent funding with one
new model, `ngo.project.grant.allocation`: each row connects one project and one
grant and records its approved funding ceiling. This is a business many-to-many
relationship implemented with two `Many2one` fields and inverse `One2many` fields.

Reuse standard tasks, project stages, milestones, updates, users, currencies,
companies, and analytic accounts. Do not introduce `ngo.project`, `ngo.donor`, a
second project date pair, or a separate editable grant/project many-to-many table.
This PR changes documentation only. Accounting integration, expense splitting,
budget revisions, and database migrations require subsequent approved work.

## 2. Investigation evidence

### Repository baseline

Inspected [grant.py](../addons/ngo_grants/models/grant.py),
[grant_rules.py](../addons/ngo_grants/domain/grant_rules.py),
[manifest](../addons/ngo_grants/__manifest__.py), views, ACLs, and tests on the
baseline commit, rather than unrelated uncommitted grant-access changes.

| Existing grant field | Current definition / behavior |
|---|---|
| `name` | Required `Char`; no grant code or uniqueness rule |
| `donor_id` | Required `Many2one('res.partner')`; one donor per grant |
| `amount` | Required `Monetary`; strictly greater than zero |
| `currency_id` | Required currency; defaults to current company's currency |
| `start_date`, `end_date` | Optional dates; end cannot precede start when both exist |
| `state` | Required selection, defaults to `draft`; actions permit `draft → active → closed` |

The addon depends only on `base`. It has no project link, company field,
allocations, budget ledger, or analytic linkage. Workflow actions validate
transitions, but direct state writes are not independently guarded. The baseline
ACL grants all internal users read/create/write, denies deletion, and has no
company record rules. Those are baseline limitations, not approved production
security. Integration must coordinate with the separate grant-access work.

### Odoo 20 models considered

Inspected the installed Community source in the running Docker image, version
`20.0-20261015`, whose `release.py` identifies upstream Odoo commit
`49529f034a60e4e9838e08e0a5616e5f2f38c601`. The installed
`project_project.py` SHA-256 is
`5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517`.
These findings use the installed dated image; the moving `20.0` branch can differ.

| Standard model / field | Finding and proposed reuse |
|---|---|
| `project.project` | Existing project entity with collaboration, security, tasks, and reporting hooks; extend in place |
| `name`, `description`, `user_id` | Project name, HTML description, manager; avoid duplicates |
| `date_start`, `date` | Start and end dates; label `date` as End Date in the NGO view |
| Built-in date constraint | Already checks `date >= date_start`; retain it and add NGO conditional completeness checks |
| `company_id`, `currency_id` | Company and computed currency; explicitly assign a company for NGO projects |
| `stage_id` / `project.project.stage` | Configurable optional project stages; folded stages are treated as closed in standard views |
| `last_update_status` / `project.update` | Health/progress reports; do not use health changes as financial authorization |
| `active` | Archive visibility; archiving alone must not close budgets or release funds |
| `project.task`, `project.task.type`, `project.milestone` | Activities, task stages, and milestones; no NGO copies needed |
| `account_id` / `account.analytic.account` | Existing project analytic dimension; retain for later actual-cost integration |

Project's manifest already depends on `analytic`, `base_setup`, `mail`,
`portal_rating`, `resource`, `web`, `web_tour`, and `digest`. Community Project's
analytic link does not establish a donor-restricted allocation ledger. Financial
budget features from other addons/editions must be evaluated before later
accounting implementation; this proposal does not assume Enterprise availability.

Sources: installed files under
`/usr/lib/python3/dist-packages/odoo/addons/project/models/` and the upstream
[project model](https://github.com/odoo/odoo/blob/49529f034a60e4e9838e08e0a5616e5f2f38c601/addons/project/models/project_project.py),
[project stages](https://github.com/odoo/odoo/blob/49529f034a60e4e9838e08e0a5616e5f2f38c601/addons/project/models/project_project_stage.py),
[project updates](https://github.com/odoo/odoo/blob/49529f034a60e4e9838e08e0a5616e5f2f38c601/addons/project/models/project_update.py),
and [manifest](https://github.com/odoo/odoo/blob/49529f034a60e4e9838e08e0a5616e5f2f38c601/addons/project/__manifest__.py).

### Docker investigation

Docker Engine client `29.1.5` and Compose `v5.0.1` are available. The existing
development Odoo, PostgreSQL, and Adminer services were already running; they
were not restarted or upgraded. Created a clean worktree from the verified main
commit and an isolated Compose project `ngo03`, with separate PostgreSQL and
Odoo volumes and randomly generated, uncommitted local credentials.

Used the locally available `ngo-erp-odoo:local` image and mounted only the clean
baseline addons read-only, so unrelated worktree changes were not installed.
This verifies the installed runtime and baseline addon together; it is not a
fresh image-build verification. The disposable installation command was:

```bash
docker compose -p ngo03 -f compose.yaml -f /private/tmp/ngo03-compose.yaml config --quiet
docker compose -p ngo03 -f compose.yaml -f /private/tmp/ngo03-compose.yaml up -d --wait db
docker compose -p ngo03 -f compose.yaml -f /private/tmp/ngo03-compose.yaml run --rm -T --no-deps odoo \
  odoo -d ngo03_design -i project,ngo_grants --test-tags /ngo_grants \
  --stop-after-init --without-demo
```

The temporary override supplies a read-only mount from the clean checkout's
`addons` directory to `/mnt/extra-addons`; `.env` uses independent passwords.
For a new machine, follow [README setup](../README.md#2-first-time-setup-junior-checklist)
and build the dated image first. Never reuse a real development database for this
probe. Runtime results are recorded in section 9.

## 3. Cardinality and relationship diagram

| Option | Benefits | Limitations | Decision |
|---|---|---|---|
| `project.project.grant_id` (grant 1:N projects) | Simplest; each grant can fund several projects | A project can have only one grant; co-funding and replacement funding require redesign | Reject unless stakeholders prohibit co-funding permanently |
| `ngo.grant.project_id` (project 1:N grants) | Supports several grants per project | A grant cannot fund multiple projects | Reject |
| Plain `Many2many` | Allows both co-funding and grants spanning projects | Relation holds membership only; no amount, period, approval, or audit data | Reject as the funding source of truth |
| Explicit allocation entity | Supports both directions plus funding limits and approval metadata | Requires aggregate checks, permissions, and concurrency control | Recommend |

```mermaid
erDiagram
    res_partner ||--o{ ngo_grant : donates
    res_company ||--o{ ngo_grant : owns
    res_company ||--o{ project_project : owns_NGO_projects
    res_users o|--o{ project_project : manages
    res_currency ||--o{ ngo_grant : denominates
    res_currency ||--o{ project_project : denominates_NGO_budget
    ngo_grant ||--o{ ngo_project_grant_allocation : funds
    project_project ||--o{ ngo_project_grant_allocation : receives
    project_project ||--o{ project_task : contains
    account_analytic_account o|--o{ project_project : tracks
    ngo_project_grant_allocation {
        int project_id FK
        int grant_id FK
        decimal amount
        date date_start
        date date_end
        string state
    }
```

Underscored diagram names map to dotted Odoo model names; allocation maps to
`ngo.project.grant.allocation`. Company links on grants and NGO requirements are
proposed additions. Each allocation has exactly one project and one grant.
A draft project or grant can have zero allocations. An active NGO project needs
at least one approved positive allocation; a grant can be active before assignment.
One donor can have many grants. Each grant has exactly one donor; a consortium
award with multiple legal donors is an open decision, not an implicit new model.
Projects derive their donors through grants; `partner_id` keeps its standard
Customer meaning and is not overwritten with a donor.

## 4. Proposed model structure and required fields

Future addon boundary: `ngo_projects` depends on `project` and `ngo_grants` (and
declares any directly used addon dependencies). It extends both existing models
using `_inherit` without `_name`, and owns the allocation model. `ngo_grants`
must not depend back on `ngo_projects`.

### Extend `project.project`

| Business field | Technical field / type | Mandatory and validation policy |
|---|---|---|
| NGO scope | New `is_ngo_project`, Boolean, default false | Apply NGO rules only when true; cannot turn off after any allocation exists |
| Project code | New `ngo_code`, Char, indexed, `copy=False` | Required for every NGO project, including draft; trim and uppercase; unique per company, including archived projects |
| Project name | Existing `name`, Char | Required by Odoo; NGO names cannot be whitespace-only |
| Description | Existing `description`, Html | Optional in draft; meaningful text required before activation |
| Project manager | Existing `user_id`, Many2one users | Required before activation; active internal user allowed in the project's company |
| Start date | Existing `date_start`, Date | Required before activation |
| End date | Existing `date`, Date | Required before activation; same-day projects allowed |
| Project company | Existing `company_id`, Many2one company | Required for every NGO project; assigned at creation and immutable once allocated |
| Budget currency | Existing `currency_id`, Many2one currency, computed | Reuse company-based computation; no independently editable NGO currency |
| NGO lifecycle status | New `ngo_state`, Selection | Required, default `draft`; values `draft`, `active`, `on_hold`, `closed`, `cancelled`; meaningful only for NGO projects |
| Project budget ceiling | New `ngo_budget_amount`, Monetary in `currency_id` | Nonnegative in draft; positive before activation; planned total project cost, not necessarily fully funded |
| Associated grants | New `ngo_allocation_ids`, One2many allocation via `project_id` | Editable through permitted allocation actions; empty in draft allowed |
| Funded budget | New `ngo_funded_amount`, computed Monetary | Sum approved allocations, including archived/closed parent records; read-only |
| Funding gap | New `ngo_funding_gap`, computed Monetary | `ngo_budget_amount - ngo_funded_amount`; read-only |

Conditional requiredness is enforced server-side, not by marking existing standard
fields globally required. NGO code uniqueness needs a database constraint on
normalized `(company_id, ngo_code)` with empty non-NGO codes stored as NULL.
Copies start with no NGO code, no allocations, and a draft lifecycle; supply a
new code before saving an NGO copy. Templates must not copy funding commitments.

`ngo_state` is the authority for NGO funding actions, distinct from optional
visual stages and health updates. Configure NGO stages to reflect the lifecycle
where used; guard changes into/out of folded stages so they cannot bypass NGO
closure checks. Keep standard health reports available but do not let an update
marked Complete authorize financial closure. A separate controlled lifecycle
field is justified by these rules; no second stage model is proposed.

### Extend `ngo.grant`

Retain every existing field and grant identity. Propose a required `company_id`
(`Many2one('res.company')`) and `allocation_ids` (`One2many` via `grant_id`).
Existing grants need explicit company mapping during a later reviewed migration;
do not infer historic ownership silently from whoever runs the upgrade.

Add read-only `allocated_amount = sum(approved allocation.amount)` and
`unallocated_amount = amount - allocated_amount`, both in the grant currency.
Require both grant dates before approving any allocation. Preserve existing
draft grants with missing dates until then. Grant amount, dates, currency, donor,
company, and state changes must revalidate dependent allocations. Freeze donor,
company, and currency after first approval; changes require an approved amendment
design. Closing a grant retains its approved allocations and historical totals.

### New `ngo.project.grant.allocation`

| Field | Odoo type / relationship | Requirement |
|---|---|---|
| `project_id` | Many2one `project.project`, `ondelete='restrict'`, indexed | Required; NGO project only |
| `grant_id` | Many2one `ngo.grant`, `ondelete='restrict'`, indexed | Required |
| `company_id` | Stored read-only related `project_id.company_id` | Required; must equal grant company |
| `currency_id` | Read-only related `grant_id.currency_id` | Required; must equal project/company currency in MVP |
| `amount` | Monetary in `currency_id` | Required and strictly positive, even in draft |
| `date_start`, `date_end` | Date | Required before approval; inclusive funding eligibility window |
| `state` | Selection `draft`, `approved`, `cancelled` | Required, default draft |
| `approved_by`, `approved_on` | Many2one users, Datetime | Set by approval action; never client-supplied |

Unique database key `(project_id, grant_id)` across all states. One row represents
the cumulative ceiling for that pair, not an installment, expense, or revision.
Reuse a cancelled pair via a guarded return-to-draft action rather than inserting
a duplicate. If separate periods or amendment versions become necessary, revisit
this key explicitly before implementation.

Use `mail.thread` on the allocation to track approval, cancellation, and ceiling
changes, plus standard create/write metadata. Chatter is useful change history,
not an immutable financial audit ledger. Do not create a budget-line model until
cost categories or revision requirements justify it. Optional grant/project
shortcut fields must be computed read-only projections of allocations.

## 5. Budget association and examples

Proposed MVP assumes one explicit company per grant/project and one common currency
per linked set. Existing foreign-currency grants remain valid registry records,
but cannot be allocated until an approved FX policy exists. Do not silently sum
USD and KHR or convert using today's rate.

Let `A(g,p)` be an approved allocation's amount in the common currency:

- For every grant: `sum_p A(g,p) <= grant.amount`.
- For every project: `sum_g A(g,p) <= project.ngo_budget_amount`.
- Unallocated grant funds and a project funding gap may remain positive.
- Draft/cancelled allocations do not reserve funds. Approved allocations do.
- These totals are funding ceilings, not cash receipts, commitments, or actual expenses.

Example: donor A's G1 is USD 100,000 and donor B's G2 is USD 60,000.
P1's budget is USD 90,000 and P2's is USD 70,000. Approve G1→P1 60,000,
G1→P2 40,000, and G2→P1 30,000. P1 is fully funded; P2 has a 30,000 funding
gap; G2 has 30,000 unallocated. G2→P2 30,000 would close that gap. Another
G1 allocation would exceed G1's ceiling and must fail.

Later expense design should link each funding split to its allocation and ensure
split totals equal the expense amount exactly. Preserve `project.account_id` as
the project analytic dimension; a project analytic balance cannot identify which
grant funded a cost. Do not create another analytic account per grant/project pair
without reviewing the accounting/reporting requirements. Until commitments,
actuals, refunds, and FX are designed, do not label allocation-minus-expenses as
"remaining spendable funds" or claim this proposal enforces spending.

## 6. Business rules and enforcement contract

All rules below are proposals for the implementation PR, not current behavior.

1. **Identity:** do not duplicate donor contacts. Grant donor is the legal funding
   counterparty; project manager is an internal user, not a donor or contact.
2. **Dates:** `date_start <= date_end` for allocation periods. On approval require
   `project.date_start <= allocation.date_start <= allocation.date_end <= project.date`
   and the equivalent inclusion within the grant's start/end dates. A project can
   outlast a grant through other funding periods; do not require the entire project
   to fit within every grant. Parent date edits must revalidate approved allocations.
3. **Project lifecycle:** allow `draft → active/cancelled`, `active → on_hold/closed`,
   and `on_hold → active/closed/cancelled`. Closed/cancelled are terminal in MVP.
   Activation requires the fields in section 4, at least one approved allocation
   from an active grant, and valid totals. Partial funding is permitted. Hold blocks
   new spending approvals; closure/cancellation must settle commitments first when
   those exist. No automatic reopening or cascade when a grant closes.
4. **Allocation lifecycle:** allow `draft → approved/cancelled`,
   `approved → cancelled`, and `cancelled → draft` by authorized actions.
   Approval requires an active grant and a draft/active/on-hold NGO project.
   Approved financial fields and endpoints are locked. An authorized amendment
   action may return an unused allocation to draft with a reason and reapproval;
   once downstream commitments/actuals exist, reduction/cancellation is blocked
   until a separately approved amendment policy can preserve those obligations.
5. **Funding totals:** enforce section 5 on approval, cancellation/amendment,
   project-budget reduction, grant-amount reduction, and relevant parent writes.
   Grant/project closure and archiving do not remove historical approved totals.
   Cancelling a project's last approved allocation requires cancelling that project
   in the same controlled operation or is rejected while active/on hold.
6. **Concurrency:** two approvals must not each consume the same capacity. A plain
   `@api.constrains` aggregate search is insufficient. Lock affected grants and
   projects in a deterministic order, recompute all approved totals, validate, and
   write in the same transaction. Amount reductions and cancellation/reapproval
   must use the same locking protocol. Decide and test the Odoo-appropriate locking
   implementation during implementation review, with two concurrent transactions.
7. **Currency and company:** no shared-company NGO projects or grants; matching
   company and currency required. Apply company consistency checks and record rules
   to allocations and parent extensions. A domain/onchange is guidance, not enforcement.
8. **Authorization:** project membership does not grant budget approval. Proposed
   roles are NGO viewer (read approved scope), project manager (edit assigned draft
   projects/allocations), and funding approver (approve/amend/cancel within company).
   Exact groups and separation of duties require team approval. No portal access to
   allocation amounts or derived donor/funding fields by default; field restrictions
   must protect aggregates as well as allocation rows. Do not compute hidden global
   donor totals into broadly readable project fields or bypass permissions with
   routine `sudo()`.
9. **Entry points:** enforce permissions, valid state transitions, and validation in
   create/write and workflow actions so imports/RPC cannot bypass buttons. Check
   parent edits as well as child edits. User-visible totals may be filtered by access;
   capacity validation must still account for all approved rows through a narrowly
   scoped authorized operation without leaking hidden records.
10. **Retention:** no hard deletion of approved or cancelled allocation history;
    only unapproved draft rows may be deleted by authorized managers. Restrict
    grant/project deletion when referenced. Archiving must retain links and totals;
    aggregation must not omit archived parents. Changing a project's company or
    NGO flag after allocation is prohibited, and neither copying nor template use
    carries approved funding into another project.

## 7. ADR-003: Reuse Project and allocate grants explicitly

**Status:** Accepted by the requester on 2026-11-03; implementation is authorized in a separate PR. Implementation still requires review before merge.
**Context:** Existing grant registry and Odoo Project must support projects funded
by multiple awards and grants funding multiple projects, with funding ceilings.

**Decision:** Extend `project.project`; retain `res.partner` and `ngo.grant`;
introduce only `ngo.project.grant.allocation` as the attributed association.
Use conditional NGO requirements and a controlled NGO lifecycle; retain standard
stages/health. Start with a same-company, same-currency funding envelope and one
row per grant/project pair. Use existing analytics later for cost attribution.

**Alternatives:** A standalone NGO project duplicates native functions; either
one-to-many direction loses a required funding case; a plain many-to-many loses
budget attributes. A second budget hierarchy or per-category ledger is premature
until categories, revisions, and accounting integration are agreed.

**Consequences:** Co-funding works without duplicating project identity; explicit
amounts support donor/project funding reports. Implementation must handle parent
revalidation, financial permissions, locking, company backfill, and protected
workflow writes. Same-currency MVP intentionally blocks cross-currency allocations.
An explicit NGO lifecycle adds a field but avoids coupling funding authorization
to optional stage configuration or subjective health reports.

## 8. Open decisions and approval checklist

The requester accepted the proposed MVP defaults on 2026-11-03. Existing-grant ownership still requires an explicit per-database mapping; deferred finance topics remain outside the implementation.

| Question for review | Proposed default | Decision owner / gate |
|---|---|---|
| Can grants fund several projects and projects have several grants? | Yes, attributed allocation entity | Project lead + grants lead; approve before model implementation |
| One donor per grant, including consortium awards? | Preserve current one-donor award | Grants lead; resolve consortium requirements before schema freeze |
| Which NGO/company owns existing grants? | Explicit reviewed backfill; no shared grants | Finance + platform; mapping required before upgrade |
| Are partially funded active projects acceptable? | Yes, with visible funding gap; spending needs separate funded-limit controls | Finance + project lead; approve before lifecycle implementation |
| Is a single company currency sufficient? | Yes for MVP allocations; retain foreign-currency grants unallocated | Finance; otherwise design FX date/rate/rounding and dual amounts first |
| One cumulative allocation per pair, or installments/periods? | One pair and one eligibility window | Grants lead; multi-period requirements change uniqueness and revision design |
| Separate NGO lifecycle vs controlled native stages? | Separate lifecycle, stage closure guarded | Project lead; confirm usability and standard reporting expectations |
| Who can approve, amend, cancel, and view funding? | Dedicated funding approver; project membership insufficient | Finance + security owner; coordinate grant-access work before implementation |
| How are committed/used allocations amended and audited? | Block reduction/cancellation once obligations exist | Finance; full revision/audit policy before expenses integrate |
| Category budgets, indirect costs, internal contributions, and fiscal periods? | Defer; internal funding must become an explicit agreed source | Finance + reporting; resolve before detailed budget/expense implementation |

The accepted MVP defaults are recorded above. Any later departure needs a reviewed amendment. No Python,
manifest dependency, schema, ACL, or production-data changes belong in this PR.

## 9. Validation and follow-up implementation checks

Documentation checks: repository validator, whitespace/diff check, relative-link
resolution, and comparison with the baseline grant source and installed Odoo 20
source all passed. The isolated `ngo03_design` database installed `project` and
the clean baseline `ngo_grants` together successfully on Odoo `20.0-20261015`.
The process exited 0 and reported `0 failed, 0 error(s) of 6 tests`; this is the
reported selected-suite total, including Odoo web test hooks, not six new design
tests. The four named baseline grant scenarios (creation, activation, negative
amount, pure rules) ran. No proposed allocation model was installed or tested.
The investigation's disposable containers and volumes were removed afterward;
the existing `ngo-erp` development services and data were left intact.

The later implementation PR must verify at least:

- Single-grant funding, co-funding, a grant spanning projects, and zero-allocation drafts.
- Required NGO fields, normalized/company-scoped code uniqueness, same-day dates,
  and unchanged ordinary Odoo project creation.
- Allocation periods within both parent periods, including a project spanning
  sequential grants; rejection of parent edits invalidating approved allocations.
- Exact-ceiling acceptance, over-allocation rejection, currency rounding, project
  budget/grant reductions, and concurrent approvals or reductions at the ceiling.
- Cross-company/currency rejection, inactive manager rejection, and portal/role
  protections for both allocation rows and derived funding/donor information.
- RPC/import workflow bypass rejection, cancellation/reapproval audit history,
  template/copy behavior, archived-total retention, and restricted deletion.
- Clean install and upgrade with existing grants and standard projects; explicit
  company backfill and compatibility with the grant-access changes.

These are acceptance scenarios for future work; this documentation PR does not
claim that the proposed models or rules already exist.

For implementation order, a proposed file layout, illustrative model excerpts,
and a reusable coding prompt after approval, see the
[implementation guide](tasks/2026-11-03-project-grant-implementation-plan.md).
