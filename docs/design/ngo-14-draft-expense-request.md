# NGO-14: Draft Expense Request

Status: draft request behavior is implemented. Depends on NGO-11 (grants, projects, allocations)
and NGO-13 (budget categories). The approval workflow is defined in
[NGO-22](ngo-22-expense-approval.md); budget consumption remains out of scope.

## 1. Facts this design relies on

Checked in the Odoo 20 image `odoo:20.0-20261015` and the repo.

- Odoo 20 has one `ir.access` model. Rows with a group are permissions (OR-ed). Rows without a
  group are restrictions (AND-ed).
- Grant states: draft, submitted, active, closed. NGO-11 makes `_transition` call
  `ngo.funding.policy._lock_parents` first.
- A grant's company can change only while it has no allocations. Currency can change only while no
  allocation was ever approved. Reviewed terms are locked after submission, except for
  `legacy_approval` grants.
- Allocation decisions go through `_decide(action)`, which calls `self._lock()` first. An approved
  allocation can go to cancelled or draft, accepts only `decision_reason` edits, and never changes
  endpoints. `(grant_id, project_id)` is unique.
- `ngo.funding.policy._lock` runs `SELECT ... FOR UPDATE` in a fixed order and bumps
  `ngo_funding_revision`. A transaction with an older snapshot fails with a serialization error and
  Odoo retries it.
- Users without a viewer role cannot read NGO projects. Allocations need read on both parents.
- Known NGO-13 gaps, not fixed here: `test_budget_line.py` creates no budget line, and
  `ngo.budget.line` has no company restriction.

## 2. Design

New addon `ngo_expenses`, depending on `ngo_projects`. It adds the expense model, inherits of grant
and allocation for the guards, security, views, tests and
`scripts/ci/check_ngo_expense_concurrency.py`. It also changes `Makefile` (addon list, test tags) and
`.github/workflows/ci-cd.yml` (addon lists, a race step).

### 2.1 Groups

| XML id | Implies | Purpose |
|---|---|---|
| `group_expense_requester` | `ngo_grants.group_grant_viewer`, `ngo_projects.group_ngo_project_viewer` | Create and edit own drafts. Read grants, projects and allocations |
| `group_expense_manager` | `group_expense_requester` | Read requests and edit/delete drafts without approval history in allowed companies; decide at the first stage |

Accepted consequence: every requester can read all grants (amount, donor, terms), NGO projects and
allocation amounts in their companies.

### 2.2 Fields (`ngo.expense.request`)

| Field | Definition | Create | Write |
|---|---|---|---|
| `requester_id` | Many2one `res.users`, required, readonly, default current user, `copy=False` | Forced to current user; other value gives `AccessError` | `AccessError` |
| `grant_id` | Many2one `ngo.grant`, required, restrict. Picker: active grants of the user's companies | Allowed | `UserError` |
| `project_id` | Many2one `project.project`, optional, restrict. Picker: NGO projects with an approved allocation from the grant | Allowed | `UserError` |
| `vendor_id` | Many2one `res.partner`, optional on Draft, restrict, company-checked. Required before submission; frozen after submission | Allowed | Allowed in Draft |
| `company_id`, `currency_id` | Related to the grant, stored, readonly | Passing them gives `AccessError` | `UserError` |
| `category_id` | Many2one `ngo.budget.category`, required, restrict. Picker: active, grant's company | Allowed | Allowed in draft |
| `amount` | Monetary in `currency_id`, required | Validated | Validated |
| `expense_date` | Date, required | Validated | Validated |
| `description` | Text, required, trimmed, not blank | Validated | Validated |
| `state` | Workflow-controlled; starts as `draft`, see [NGO-22](ngo-22-expense-approval.md) | Only `draft` | `UserError` |

The display name comes from grant name and date. There is no `name` field.

### 2.3 Access

```csv
id,name,model_id,group_id/id,operation,domain
ngo_expense_company_boundary,Expense request company boundary,ngo.expense.request,,crud,"[('company_id', 'in', company_ids)]"
ngo_expense_workflow_write_boundary,Expense request workflow write boundary,ngo.expense.request,,u,"[]"
ngo_expense_draft_delete_boundary,Expense request draft-only deletion,ngo.expense.request,,d,"[('state', '=', 'draft')]"
ngo_expense_requester,Expense requester own requests,ngo.expense.request,ngo_expenses.group_expense_requester,crud,"[('requester_id', '=', user.id)]"
ngo_expense_manager,Expense manager all requests,ngo.expense.request,ngo_expenses.group_expense_manager,crud,
ngo_expense_grant_approver_review,Grant approver expense decisions,ngo.expense.request,ngo_grants.group_grant_approver,u,"[('state', '=', 'pending_grant_approver')]"
ngo_expense_grant_approver_audit,Grant approver expense history,ngo.expense.request,ngo_grants.group_grant_approver,r,"[('state', 'in', ['pending_grant_approver', 'approved_pending_reservation', 'rejected'])]"
```

Effective rule: group permissions are combined with the company boundary; requesters see their
own requests, managers see requests in allowed companies, and Grant Approvers see only their
review-stage and history states. Deletion remains restricted to Draft.

NGO-22 adds Grant Approver access only to requests at the Grant Approver stage and to final
approval history; the role does not expose unrelated drafts or manager-stage requests.

NGO-23 adds Purchase User read access only to `approved_pending_reservation` requests in the
user's allowed companies so they can link an RFQ. Purchase access does not permit editing the
expense request.

### 2.4 Model rules

- **Create:** reject a `requester_id` other than the current user, any company or currency value,
  and any state other than `draft`. Check the raw amount before `super()` so NaN and infinity never
  reach Monetary conversion. Take the funding locks (2.7), call `super()`, then validate links.
- **Write:** reject `requester_id` changes, changes to grant, project, company, currency or state,
  and edits to non-draft requests. Validate links again. Check the category is active only if
  `category_id` changed.
- **Delete:** drafts without approval history only. NGO-22 retains returned requests with audit
  events so their decisions cannot be removed.
- **Links:** the grant is `active` and has a company. The category belongs to the grant's company
  and is active when newly selected. Without a project, the date is inside the grant period. With a
  project, an approved allocation for (grant, project) exists and the date is inside its window
  (NGO-11 guarantees shared company, currency and window). The amount is positive at currency
  precision.
- **`domain/expense_rules.py`** (standard library only): `validate_expense_amount` rejects bool,
  non-numbers, NaN, infinity, zero and negatives. `validate_expense_date` rejects a missing date, an
  incomplete period (such as a legacy grant without dates) and dates outside `[start, end]`,
  inclusive.

Draft edits and deletes do not change funding links. Submission and decisions take the funding
lock so parent funding mutations cannot race a request between draft, review, and terminal
outcomes.

### 2.5 Funding guards

A blocking request is any `ngo.expense.request` in
`draft`, `pending_manager`, `pending_grant_approver`, or `approved_pending_reservation`. Guards
check it with `sudo().search_count(..., limit=1)`, with a code comment: the check must see requests
the caller cannot read, and returns only a boolean. Each guard locks before it checks.

| Hook | Blocks when | Lock first |
|---|---|---|
| `ngo.grant._transition` for `close` | The grant has an unresolved request | `_lock_parents(grants=self.ids)` |
| `ngo.project.grant.allocation._decide` for `cancel` or `return` of an approved allocation | An unresolved request has the same grant and project | `self._lock()` |
| `ngo.grant.write` with `company_id` or `currency_id` | The grant has an unresolved request | `_lock_parents(grants=self.ids)` |
| `ngo.grant.write` with `start_date` or `end_date` | A grant-only request would fall outside the new period | `_lock_parents(grants=self.ids)` |

Project-linked drafts sit inside the allocation window, which NGO-11 keeps inside the grant period,
so the period guard checks only grant-only requests. Each guard raises `UserError` naming the action
and telling the user to resolve the request first, without amounts or requester names.

### 2.6 When related records change

| Change | Effect | Source |
|---|---|---|
| Grant closed; approved allocation cancelled or returned | Refused while unresolved requests exist | Guard |
| Grant company, currency or period (legacy or allocation-free grants) | Refused if an unresolved request would be invalidated | Guard. NGO-11 freezes company and currency once allocations exist |
| Grant or project period, with allocations | Allocation window is re-validated, so linked requests stay inside | NGO-11 |
| Project company or scope; approved allocation amount, dates, endpoints | Impossible | NGO-11 |
| Project archived | Requests keep their project link; approval revalidates the approved allocation | None |
| Category archived | Drafts keep it and stay editable; cannot be newly selected | B7 |
| Requester deactivated or loses the group | Drafts stay; managers edit or delete them | B5 |
| Allocation or grant amount reduced | No effect; drafts do not reserve funding | Business rule |

### 2.7 Concurrency

Rule: a draft never exists on a closed grant, on a project whose allocation is not approved, or with
a company, currency or date that disagrees with its grant.

Every operation that could break it locks overlapping rows in NGO-11's lock order. Expense create
and workflow transitions lock the grant, the project (if any) and their allocations, and bump both
revisions. Grant close and identity or period edits lock the grant. Allocation cancel or return
locks the allocation, its grant and its project. The transaction that locks second waits, then
retries after a serialization error or sees the new state, so a request transition and an
orphaning change cannot both commit.

`scripts/ci/check_ngo_expense_concurrency.py`, modelled on `scripts/ci/check_ngo_project_concurrency.py`,
runs four races with independent committed cursors: create vs grant close, vs allocation cancel, vs
allocation return, and vs a legacy grant currency change. Exactly one side wins and the rule holds.
CI runs it after the Odoo tests.

Accepted cost: expense creation bumps `ngo_funding_revision` on its grant and project, so a
concurrent funding edit on the same grant may retry once.

## 3. Business decisions

| ID | Question | Decision |
|---|---|---|
| B1 | Must expenses use an approved allocation? | No. Grant-only expenses are allowed. With a project, an approved (grant, project) allocation is required |
| B2 | Requester visibility | Own requests only |
| B3 | Budget line required for (allocation, category)? | No |
| B4 | Funding changes while requests are open | Block grant close, allocation cancel and return, and identity or period edits that would invalidate a draft or an in-review/approved-pending-reservation request |
| B5 | Managers delete others' drafts? Orphaned drafts? | Yes, for drafts without approval history. NGO-22 retains returned requests with history |
| B6 | Requester access to grants, projects, allocations | Inherit Grant Viewer and NGO Project Viewer |
| B7 | Archived category on an existing draft | Kept and still editable |

Earlier decisions: only active grants; category editable in draft; requester is always the
authenticated creator; managers may edit all drafts.

Consequence: under B4 a forgotten draft blocks closing its grant until someone deletes it. Later
submission and approval work should add a bulk way to resolve drafts.

## 4. Tests

Tests go in `addons/ngo_expenses/tests/`, named per AGENTS.md, with real non-admin users from
`new_test_user`. Fixture `ExpenseCase(FundingCase)` has users `requester`, `other_requester`
(company A), `requester_b` (B), `requester_ab` (A and B), `expense_manager` (A) and
`requester_grant_approver` (requester plus `ngo_grants.group_grant_approver`). `setUp` creates an
active grant, project, approved allocation and category as `grant_manager`, plus a legacy active
grant for guard tests. Use fixed dates, never `today()`.

Legacy-grant tests set the audit field `legacy_approval` with one parameterized `UPDATE` in setup,
then `invalidate_recordset()`, commented as simulating migrated data. The ORM rejects it on create
and write, and only `addons/ngo_grants/migrations/20.0.1.3.0/post-migrate.py` sets it. Production
code adds no such path.

Cover:

- **Rules:** every invalid amount and date case in 2.4, and the date bounds.
- **Request:** every rejection in 2.2 and 2.4, a valid grant-only and project-linked draft, an
  archived category on an existing draft (B7), a batch with one invalid row creating nothing, and
  the workflow update and draft-delete boundaries being loaded.
- **Guards:** each row in 2.5 refuses while an affected request remains unresolved and succeeds
  after it is rejected or deleted. Cancel succeeds with only grant-only drafts. A guard still
  blocks when the grant manager cannot read the request.
- **Permissions:** foreign rows are hidden from `search`, `search_count` and `read_group`, and a
  direct read gives `AccessError`. A mixed-ownership batch write or delete fails as a whole.
  Grant roles do not widen a requester's scope beyond their permitted review states. Managers edit
  and delete foreign and orphaned drafts without approval history (B5) but cannot change the
  requester. Company B users cannot see company A, and a multi-company
  user with `allowed_company_ids=[A]` does not see B. Portal users and plain employees are denied.
  A requester can read the grant, project and allocation (B6).
- **Budget neutrality:** create, edit and delete a grant-only and a project-linked request, each for
  the full available amount. As `grant_manager`, after `invalidate_all()`, this snapshot must match
  the baseline after each step: grant `ngo_allocated_amount`, `ngo_remaining_amount`, `amount`;
  project `ngo_funded_amount`, `ngo_remaining_amount`, `ngo_budget_amount`; allocation `amount` and
  `state`; `ngo.budget.line` count and amounts. `ngo_funding_revision` is excluded because expense
  creation bumps it on purpose.
- **Concurrency script:** the four races in 2.7.

## 5. Acceptance criteria

1. Requesters create and edit their own drafts, grant-only or project-linked. Managers edit and
   delete any draft in their companies.
2. Invalid values and links are rejected with `ValidationError`. Identity, grant, project, derived
   fields and state cannot be set or changed outside 2.2.
3. Creating, editing or deleting a draft changes no grant, project, allocation or budget-line
   figure.
4. While a draft, in-review, or approved-pending-reservation request exists, its grant cannot be
   closed, its approved allocation cannot be cancelled or returned, and its grant's company,
   currency or period cannot change in a way that invalidates it, even under concurrent
   transactions.
5. Company isolation and own-only visibility hold for direct reads, searches, aggregates and
   batches.
6. `make quality` passes. On a fresh database,
   `make test TEST_DB=<new db> ADDONS=ngo_grants,ngo_projects,ngo_expenses TEST_TAGS=/ngo_grants,/ngo_projects,/ngo_expenses`
   runs more than the baseline 176 tests with 0 failures. `make test-update` passes on a database
   first installed with `ngo_grants,ngo_projects`. The concurrency script passes.

A test run on a reused database that already has the modules installed reports 0 tests. Use a fresh
one.

Not yet verified: every test and script above (no code exists), `make quality`,
`make test-update` and UI behavior.
