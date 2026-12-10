# NGO-03: Project, donor, grant and budget design

**Status:** MVP defaults accepted 2026-11-03, reconfirmed 2026-11-07. This is a design only.
The allocation model does not exist in code yet.
**Decision record:** [ADR-0003](../adr/0003-project-grant-allocation.md)
**Contract and sign-off gates:** [NGO-07](ngo-07-grant-project-contract.md)

## 1. Summary

- Extend Odoo's `project.project` in a future `ngo_projects` addon.
- Keep donors as `res.partner`. Keep awards as `ngo.grant`.
- Add one model, `ngo.project.grant.allocation`. Each row links one project to one grant and holds
  the approved funding ceiling. It is a many-to-many with data, built from two `Many2one` fields.
- Reuse tasks, stages, milestones, updates, users, currencies, companies and analytic accounts.
- Do not add `ngo.project`, `ngo.donor`, a second pair of project dates, or a plain editable
  grant/project many-to-many.
- Out of scope: accounting, expense splitting, budget revisions, migrations.

## 2. What exists today

### Grants (`ngo.grant`)

| Field | Behavior |
|---|---|
| `name` | Required `Char`. No code, no uniqueness. |
| `donor_id` | Required `Many2one('res.partner')`. One donor per grant. |
| `amount` | Required `Monetary`, greater than zero. |
| `currency_id` | Required. Defaults to the company currency. |
| `start_date`, `end_date` | Optional. End cannot be before start. |
| `state` | `draft`, `active`, `closed`. Actions allow `draft → active → closed`. |

The addon depends only on `base`. There is no project link, company field, allocation, budget or
analytic link. Direct writes to `state` are not guarded.

Since the first baseline, NGO-02 added Grant Viewer (`r`) and Grant Manager (`cru`) groups and a
server-side `_check_manager_access()` on the grant `action_*` methods
(`addons/ngo_grants/models/grant.py`). There are still no company record rules. Funding
permissions must reuse these groups and checks.

### Odoo 20 models reused

Checked against the installed image `20.0-20261015`.

| Model / field | Use |
|---|---|
| `project.project` | The project. Extend in place. |
| `name`, `description`, `user_id` | Name, HTML description, manager. |
| `date_start`, `date` | Start and end. Label `date` as End Date in the NGO view. Odoo already checks `date >= date_start`. |
| `company_id`, `currency_id` | Company, and currency computed from it. |
| `stage_id` | Optional visual stages. Folded stages count as closed in standard views. |
| `last_update_status`, `project.update` | Health reports. Never use them to authorize money. |
| `active` | Archiving must not close budgets or release funds. |
| `project.task`, `project.milestone` | Used as is. |
| `account_id` | Project analytic account. Keep for later cost tracking. |

Community Project's analytic link cannot tell which grant funded a cost. We do not assume
Enterprise budget features.

## 3. Cardinality

| Option | Problem | Decision |
|---|---|---|
| `project.project.grant_id` | A project gets one grant only. No co-funding. | Reject |
| `ngo.grant.project_id` | A grant funds one project only. | Reject |
| Plain `Many2many` | Membership only. No amount, period, approval or audit. | Reject |
| Allocation model | Needs aggregate checks, permissions and locking. | Use |

Rules:

- Each allocation has exactly one project and one grant.
- A draft project or grant can have zero allocations.
- An active NGO project needs at least one approved allocation with a positive amount.
- A grant can be active before it is allocated.
- A grant has one donor. A consortium award with several donors is an open decision.
- Projects get their donors through grants. `partner_id` keeps its Customer meaning.
- Company links on grants are a proposed addition. A project has no stored currency link. Odoo
  computes `currency_id` from the company.

```mermaid
erDiagram
    res_partner ||--o{ ngo_grant : donates
    res_company ||--o{ ngo_grant : owns
    res_company ||--o{ project_project : owns_NGO_projects
    res_users o|--o{ project_project : manages
    ngo_grant ||--o{ ngo_project_grant_allocation : funds
    project_project ||--o{ ngo_project_grant_allocation : receives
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

## 4. Models and fields

Addon `ngo_projects` depends on `project` and `ngo_grants`. It extends both models with
`_inherit` and owns the allocation model. `ngo_grants` must not depend back on it.

### `project.project` additions

| Field | Type | Rule |
|---|---|---|
| `is_ngo_project` | Boolean, default false | NGO rules apply only when true. Cannot be turned off once an allocation exists. |
| `ngo_code` | Char, indexed, `copy=False` | Required for NGO projects, even in draft. Trimmed, uppercase. Unique per company, archived included. |
| `ngo_state` | Selection, default `draft` | `draft`, `active`, `on_hold`, `closed`, `cancelled`. |
| `ngo_budget_amount` | Monetary in `currency_id` | Not negative in draft. Positive before activation. Planned total cost, not necessarily fully funded. |
| `ngo_allocation_ids` | One2many via `project_id` | Edited only through permitted allocation actions. |
| `ngo_funded_amount` | Computed Monetary | Sum of approved allocations, archived and closed parents included. Read-only. |
| `ngo_funding_gap` | Computed Monetary | `ngo_budget_amount - ngo_funded_amount`. Read-only. |

Existing fields with NGO rules:

| Field | Rule |
|---|---|
| `name` | Not whitespace-only. |
| `description` | Meaningful text before activation. |
| `user_id` | Required before activation. Active internal user in the project's company. |
| `date_start`, `date` | Both required before activation. Same-day projects are allowed. |
| `company_id` | Required for NGO projects. Immutable once allocated. |
| `currency_id` | Computed from the company. Not editable. |

Other rules:

- Required-before-activation rules are enforced on the server. Do not make the standard fields
  globally required.
- `(company_id, ngo_code)` needs a database unique constraint. Non-NGO codes are NULL.
- Copies start with no code, no allocations and `ngo_state = draft`. Templates must not copy
  funding.
- `ngo_state` decides funding actions. Stages and health updates do not. Guard moves into and out
  of folded stages so they cannot skip closure checks. A "Complete" update never authorizes
  financial closure.

### `ngo.grant` additions

- Required `company_id`. Add `allocation_ids` (`One2many` via `grant_id`).
- Existing grants need an explicit company mapping in a reviewed migration. Never infer it from
  whoever runs the upgrade.
- Read-only `allocated_amount` (sum of approved allocations) and
  `unallocated_amount = amount - allocated_amount`, in the grant currency.
- Both grant dates are required before any allocation is approved. Old drafts without dates stay
  valid until then.
- Changes to amount, dates, currency, donor, company or state must revalidate allocations.
- Donor, company and currency are frozen after the first approval. Changing them needs an approved
  amendment design.
- Closing a grant keeps its approved allocations and totals.

### `ngo.project.grant.allocation`

| Field | Type | Rule |
|---|---|---|
| `project_id` | Many2one `project.project`, `ondelete='restrict'`, indexed | Required. NGO project only. |
| `grant_id` | Many2one `ngo.grant`, `ondelete='restrict'`, indexed | Required. |
| `company_id` | Stored related `project_id.company_id` | Must equal the grant company. |
| `currency_id` | Related `grant_id.currency_id` | Must equal the project company currency in the MVP. |
| `amount` | Monetary | Required, greater than zero, even in draft. |
| `date_start`, `date_end` | Date | Required before approval. Inclusive eligibility window. |
| `state` | Selection | `draft` (default), `approved`, `cancelled`. |
| `approved_by`, `approved_on` | Many2one users, Datetime | Set by the approval action only. |

- Unique key `(project_id, grant_id)` across all states. A row is the cumulative ceiling for the
  pair. It is not an installment, expense or revision.
- Reuse a cancelled pair through a guarded return-to-draft action. Do not insert a duplicate. If
  separate periods or amendments are needed, revisit this key before implementation.
- Use `mail.thread` to track approval, cancellation and ceiling changes. Chatter is change
  history, not an immutable financial ledger.
- No budget-line model yet. [NGO-04](ngo-04-grant-budget-reporting.md) proposes one per
  allocation and expense category.
- Any shortcut fields on grant or project are read-only projections of allocations.

## 5. Budget rules and example

MVP: one company per grant or project, and one common currency per linked set. Foreign-currency
grants stay valid in the registry but cannot be allocated until an FX policy exists. Never add
USD and KHR, and never convert at today's rate.

Let `A(g,p)` be an approved allocation amount.

- Per grant: `sum_p A(g,p) <= grant.amount`.
- Per project: `sum_g A(g,p) <= project.ngo_budget_amount`.
- Unallocated grant money and a project funding gap may stay positive.
- Draft and cancelled allocations reserve nothing. Approved ones do.
- These are funding ceilings. They are not cash received, commitments or expenses.

Example: G1 is USD 100,000 (donor A). G2 is USD 60,000 (donor B). P1 budget is 90,000. P2 budget
is 70,000. Approve G1→P1 60,000, G1→P2 40,000 and G2→P1 30,000. P1 is fully funded. P2 has a
30,000 gap. G2 has 30,000 unallocated. G2→P2 30,000 would close the gap. Any further G1
allocation exceeds G1's ceiling and must fail.

Later expense work:

- Link each funding split to its allocation. Splits must add up to the expense exactly.
- Keep `project.account_id` as the project analytic dimension. Do not add an analytic account per
  grant/project pair without a reporting review.
- Do not call allocation minus expenses "remaining spendable funds". This design does not enforce
  spending.

## 6. Business rules

All of these are proposals for the implementation, not current behavior.

1. **Identity.** Do not duplicate donor contacts. The grant donor is the legal funder. The project
   manager is an internal user, not a donor.
2. **Dates.** Allocation `date_start <= date_end`. On approval, the allocation window must fit
   inside both the project dates and the grant dates. A project may outlast a grant through other
   funding periods. Editing parent dates revalidates approved allocations.
3. **Project lifecycle.** Allowed: `draft → active/cancelled`, `active → on_hold/closed`,
   `on_hold → active/closed/cancelled`. Closed and cancelled are final in the MVP.
   - Activation needs the fields in section 4, at least one approved allocation from an active
     grant, and valid totals. Partial funding is allowed.
   - Hold blocks new spending approvals.
   - Closing or cancelling must first settle commitments, once commitments exist.
   - Nothing reopens or cascades when a grant closes.
4. **Allocation lifecycle.** Allowed: `draft → approved/cancelled`, `approved → cancelled`,
   `cancelled → draft`.
   - Approval needs an active grant and a draft, active or on-hold NGO project.
   - Approved amounts and endpoints are locked.
   - An authorized amendment may return an unused allocation to draft, with a reason and
     reapproval.
   - Once commitments or actuals exist, reduction and cancellation are blocked until an amendment
     policy protects them.
5. **Totals.** Enforce section 5 on approval, cancellation, amendment, and on any reduction of
   project budget or grant amount. Closing or archiving keeps historical totals. Cancelling a
   project's last approved allocation must cancel the project in the same operation, or be
   rejected while the project is active or on hold.
6. **Concurrency.** A plain `@api.constrains` aggregate check is not enough: two approvals could
   use the same capacity. Lock the affected grants and projects in a fixed order, recompute totals,
   validate and write in one transaction. Reductions, cancellations and reapprovals use the same
   protocol. Test it with two concurrent transactions. The exact protocol is in
   [NGO-04 section 8](ngo-04-grant-budget-reporting.md#8-concurrency-risks-and-transaction-requirements).
7. **Company and currency.** No shared-company projects or grants. Company and currency must
   match. Use consistency checks and record rules. An onchange or view domain is not enforcement.
8. **Authorization.** Project membership does not allow budget approval. Proposed roles:
   - NGO viewer: reads approved scope.
   - Project manager: edits assigned draft projects and allocations.
   - Funding approver: approves, amends and cancels within the company.
   Exact groups and separation of duties need team approval. Portal users get no access to
   allocation amounts or donor and funding fields. Protect aggregates as well as rows. Do not put
   hidden global totals in broadly readable fields, and do not use routine `sudo()`.
9. **Entry points.** Enforce permissions, transitions and validation in create, write and workflow
   actions, so imports and RPC cannot skip buttons. Check parent edits as well as child edits.
   Displayed totals may be filtered by access, but capacity checks must still count all approved
   rows, through a narrow authorized operation that leaks nothing.
10. **Retention.** Never hard-delete approved or cancelled allocations. Only unapproved drafts can
    be deleted, by authorized managers. Block deleting referenced grants and projects. Archiving
    keeps links and totals. Changing a project's company or NGO flag after allocation is
    forbidden. Copies and templates never carry approved funding.

## 7. Open decisions

The requester accepted the proposed defaults. Later changes need a reviewed amendment.
Existing-grant company ownership still needs a per-database mapping.

| Question | Default | Owner / gate |
|---|---|---|
| Can grants fund several projects, and projects have several grants? | Yes, through allocations | Project lead + grants lead, before model work |
| One donor per grant, including consortium awards? | One donor | Grants lead, before schema freeze |
| Which company owns existing grants? | Reviewed backfill. No shared grants. | Finance + platform, before upgrade |
| Are partly funded active projects acceptable? | Yes, with a visible gap. Spending needs separate limits. | Finance + project lead, before lifecycle work |
| Is one company currency enough? | Yes. Foreign-currency grants stay unallocated. | Finance. Otherwise design FX date, rate, rounding and dual amounts first. |
| One cumulative allocation per pair, or installments? | One pair, one window | Grants lead. Multi-period needs a new key and revision design. |
| Separate NGO lifecycle, or guarded native stages? | Separate lifecycle, guarded stage closure | Project lead |
| Who approves, amends, cancels and views funding? | A funding approver role. Membership is not enough. | Finance + security owner, building on the NGO-02 groups |
| How are used allocations amended and audited? | Block reduction and cancellation once obligations exist | Finance, before expenses integrate |
| Category budgets, indirect costs, internal contributions, fiscal periods? | Deferred. Internal funding must become an explicit source. | Finance + reporting |

## 8. Acceptance cases for the implementation

- Single grant, co-funding, one grant spanning projects, and zero-allocation drafts.
- Required NGO fields, normalized and company-scoped code uniqueness, same-day dates, and normal
  Odoo project creation unchanged.
- Allocation windows inside both parent periods, including a project with sequential grants.
  Parent edits that break an approved allocation are rejected.
- Exact-ceiling acceptance, over-allocation rejection, currency rounding, reductions of project
  budget and grant amount, and concurrent approvals or reductions at the ceiling.
- Cross-company and cross-currency rejection, inactive manager rejection, and portal and role
  protection of allocation rows and of derived funding and donor data.
- Rejection of RPC and import bypasses. Audit history for cancel and reapprove. Copy and template
  behavior. Archived totals kept. Restricted deletion.
- Clean install and upgrade with existing grants and standard projects, explicit company backfill,
  and compatibility with the NGO-02 grant groups.

The baseline check on 2026-11-03 installed `project` and `ngo_grants` together on Odoo
`20.0-20261015`. The four baseline grant scenarios passed. The proposed allocation model was not
installed or tested.
