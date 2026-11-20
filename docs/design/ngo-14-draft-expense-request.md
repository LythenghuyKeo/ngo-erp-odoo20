# NGO-14 — Draft Expense Request (design note, revision 5)

Status: **proposal, not implemented.** Business decisions recorded in § 4 (operator answers,
2026-11-20). Code below is a design sketch; only the baseline in § 1 has been executed.

Issue: NGO-14 (EPIC-03). Depends on NGO-11 (grants, projects, allocations) and NGO-13
(budget categories). Out of scope: submission, approval, budget consumption.

Revision 5 changes, driven by the decisions: grant-only expenses are allowed (project optional);
funding changes that would orphan a draft are **blocked** while drafts exist, so NGO-14 adds guards
on grant close, allocation cancel/return and grant identity/period edits; those guards and expense
creation share NGO-11's row-lock protocol; requesters inherit the grant and NGO project viewer roles.

## 1. Verified baseline (inspected and executed 2026-11-20)

| Fact | Evidence |
|---|---|
| Odoo 20 has no `ir.rule` and no `ir.model.access`; one `ir.access` model holds both. Rows with a group are *permissions* (OR-ed); rows without a group are *restrictions* (AND-ed). | Image `odoo:20.0-20261015`, `odoo/addons/base/models/ir_access.py` (`_compute_kind`, `_get_failed_accesses`) |
| Many2one display names are read with `sudo()`; selecting a record runs as the user. | `odoo/orm/fields_relational.py` lines 363-370 |
| Repo CSV header `id,name,model_id,group_id/id,operation,domain`; domains use `company_ids`, `user`. | `addons/ngo_projects/security/ir.access.csv` |
| Grant states draft → submitted → active → closed (submitted → draft on return); `close` goes through `_transition`, which NGO-11 overrides to call `ngo.funding.policy._lock_parents` first. | `addons/ngo_grants/models/grant.py`, `addons/ngo_projects/models/grant.py` |
| Grant company may change only while the grant has no allocations; currency only while no allocation was ever approved; reviewed terms (including currency and dates) are locked after submission **except** for `legacy_approval` grants. | `addons/ngo_projects/models/grant.py`, `addons/ngo_grants/models/grant.py` (`_check_reviewed_terms_editable`) |
| Allocation decisions go through `_decide(action)`, which calls `self._lock()` before any check; approved → cancelled and approved → draft are possible; approved allocations accept only `decision_reason` edits; endpoints never change; `(grant_id, project_id)` is unique. | `addons/ngo_projects/models/allocation.py` |
| `ngo.funding.policy._lock` takes `SELECT … FOR UPDATE` in a fixed global order and bumps `ngo_funding_revision`, so a transaction whose repeatable-read snapshot predates a concurrent locked change fails with a serialization error and Odoo retries it. CI runs a two-transaction race script. | `addons/ngo_projects/models/funding_policy.py`, `scripts/check_ngo_project_concurrency.py`, `.github/workflows/ci-cd.yml` |
| Non-viewers cannot read NGO projects (restriction `ngo_project_read_boundary`); allocations need read on both parents. | `addons/ngo_projects/security/ir.access.csv` |
| Fixtures: `FundingCase` has `company_a`, `company_b`, `grant_manager`, `approver`, `manager`, `_grant(active=True)` (period 2026-01-01..2026-12-31), `_project()`, `_allocation()` (2026-02-01..2026-11-30), `_as_approver()`. | `addons/ngo_projects/tests/common.py` |
| Baseline: `make test TEST_DB=ngo_test_ngo14_base` (fresh DB) → `0 failed, 0 error(s) of 176 tests`. A run on the reused `ngo_test` reported `0 tests` because the modules were already installed. | Executed locally 2026-11-20 |
| Pre-existing NGO-13 gaps (not fixed here): `test_budget_line.py` creates no budget line; `ngo.budget.line` has no company restriction. | `addons/ngo_projects/tests/test_budget_line.py`, `addons/ngo_projects/security/ir.access.csv` |

## 2. Design

New addon ngo_expenses (depends on `ngo_projects`). New files:
addons/ngo_expenses/__manifest__.py, domain/expense_rules.py, models/expense_request.py,
models/grant.py, models/allocation.py, security/expense_security.xml, security/ir.access.csv,
views/expense_views.xml, tests/common.py, tests/test_expense_rules.py,
tests/test_expense_request.py, tests/test_expense_funding_guards.py,
tests/test_expense_permissions.py, tests/test_expense_budget_neutrality.py, and
scripts/check_ngo_expense_concurrency.py. Existing files to change: `Makefile` (ADDONS,
TEST_TAGS) and `.github/workflows/ci-cd.yml` (addon lists and a race step).

### 2.1 Groups (B6 = a)

| XML id | Implies | Purpose |
|---|---|---|
| `group_expense_requester` | `ngo_grants.group_grant_viewer`, `ngo_projects.group_ngo_project_viewer` | File and maintain own drafts; read grants, NGO projects and allocations of their companies |
| `group_expense_manager` | `group_expense_requester` | Read, edit and delete all drafts in allowed companies |

Accepted consequence (B6): every requester can read all grants (amount, donor, terms), NGO
projects and allocation amounts in their companies.

### 2.2 Fields

| Field | Definition | Create | Write |
|---|---|---|---|
| `requester_id` | M2o `res.users`, required, readonly, default `env.user`, `copy=False`, index | forced to `env.uid`; other value → `AccessError` | `AccessError` |
| `grant_id` | M2o `ngo.grant`, required, `ondelete="restrict"`, index; picker: active grants of the user's companies | allowed | `UserError` |
| `project_id` | M2o `project.project`, **optional** (B1), `ondelete="restrict"`, index; picker: NGO projects with an approved allocation from the chosen grant | allowed | `UserError` |
| `company_id`, `currency_id` | related `grant_id.company_id` / `grant_id.currency_id`, stored, readonly | passing them → `AccessError` | `UserError` |
| `category_id` | M2o `ngo.budget.category`, required, restrict; picker: grant company, active | allowed | allowed (draft) |
| `amount` | Monetary on `currency_id`, required | validated | validated |
| `expense_date` | Date, required | validated | validated |
| `description` | Text, required, trimmed non-blank | validated | validated |
| `state` | Selection `[("draft", "Draft")]`, required, readonly, `copy=False` | only `draft` | `UserError` |

Display name computed from grant name and date (no `name` field).

### 2.3 Access (Odoo 20 `ir.access.csv`)

```csv
id,name,model_id,group_id/id,operation,domain
ngo_expense_company_boundary,Expense request company boundary,ngo.expense.request,,crud,"[('company_id', 'in', company_ids)]"
ngo_expense_draft_boundary,Expense request draft-only changes,ngo.expense.request,,ud,"[('state', '=', 'draft')]"
ngo_expense_requester,Expense requester own requests,ngo.expense.request,ngo_expenses.group_expense_requester,crud,"[('requester_id', '=', user.id)]"
ngo_expense_manager,Expense manager all requests,ngo.expense.request,ngo_expenses.group_expense_manager,crud,
```

Effective domain = (requester OR manager permission) AND company restriction AND, for update and
delete, draft restriction. Users with neither group have no permission. `company_ids` is the active
company selection.

### 2.4 Expense model sketch

```python
IMMUTABLE = frozenset({"grant_id", "project_id", "company_id", "currency_id", "state"})
DERIVED = frozenset({"company_id", "currency_id"})


@api.model_create_multi
def create(self, vals_list):
    prepared = []
    for vals in vals_list:
        values = dict(vals)
        if values.get("requester_id", self.env.uid) != self.env.uid:
            raise AccessError(self.env._("Expense requests are always filed by the current user."))
        if DERIVED.intersection(values):
            raise AccessError(self.env._("Company and currency come from the grant."))
        if values.get("state", "draft") != "draft":
            raise UserError(self.env._("Expense requests start as drafts."))
        values["requester_id"] = self.env.uid
        self._check_amount_value(values.get("amount"))
        prepared.append(values)
    self._lock_funding(prepared)
    requests = super().create(prepared)
    requests._validate_links(check_category_active=True)
    return requests


def _lock_funding(self, vals_list):
    # Same lock protocol as NGO-11 funding mutations, so a concurrent close, cancel,
    # return or grant identity edit serializes with this create (see § 2.7).
    grant_ids = {v["grant_id"] for v in vals_list if v.get("grant_id")}
    project_ids = {v["project_id"] for v in vals_list if v.get("project_id")}
    allocations = self.env["ngo.funding.policy"]._allocations(grant_ids, project_ids)
    self.env["ngo.funding.policy"]._lock(grant_ids, project_ids, allocations.ids)


def write(self, vals):
    if "requester_id" in vals:
        raise AccessError(self.env._("The requester cannot be changed."))
    if IMMUTABLE.intersection(vals):
        raise UserError(self.env._("Grant, project, company, currency and state cannot be changed."))
    if any(request.state != "draft" for request in self):
        raise UserError(self.env._("Only draft expense requests can be edited."))
    if "amount" in vals:
        self._check_amount_value(vals["amount"])
    result = super().write(vals)
    self._validate_links(check_category_active="category_id" in vals)
    return result


@api.ondelete(at_uninstall=False)
def _unlink_only_draft(self):
    if any(request.state != "draft" for request in self):
        raise UserError(self.env._("Only draft expense requests can be deleted."))


def _validate_links(self, check_category_active):
    Allocation = self.env["ngo.project.grant.allocation"]
    for request in self:
        grant, project, category = request.grant_id, request.project_id, request.category_id
        if grant.state != "active":
            raise ValidationError(self.env._("Expenses can only be requested on active grants."))
        if not grant.company_id:
            raise ValidationError(self.env._("The grant has no assigned company."))
        if category.company_id != grant.company_id:
            raise ValidationError(self.env._("The budget category must belong to the grant's company."))
        if check_category_active and not category.active:
            raise ValidationError(self.env._("Archived budget categories cannot be used."))
        period = (grant.start_date, grant.end_date)
        if project:
            allocation = Allocation.search(
                [("grant_id", "=", grant.id), ("project_id", "=", project.id), ("state", "=", "approved")],
                limit=1,
            )
            if not allocation:
                raise ValidationError(self.env._("The grant does not fund this project (no approved allocation)."))
            period = (allocation.date_start, allocation.date_end)
        try:
            validate_expense_amount(request.amount)
            validate_expense_date(request.expense_date, *period)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if request.currency_id.compare_amounts(request.amount, 0) <= 0:
            raise ValidationError(self.env._("Expense amount must be positive at currency precision."))
```

Domain rules (standard library only): `validate_expense_amount` rejects bool, non-number, NaN,
infinity, zero and negatives; `validate_expense_date` rejects a missing date, an incomplete period
(e.g. a legacy grant without dates) and dates outside `[start, end]` inclusive. Raw amounts are
checked before `super()` so NaN/infinity never reach Monetary conversion. With a project, NGO-11
guarantees the allocation's grant and project share company, currency and window.

Edits and deletes take no funding lock: the guards below only depend on whether a draft *exists*,
and an existing draft is already committed and visible to them.

### 2.5 Funding guards (B4 = block)

A *blocking draft* is any `ngo.expense.request` with `state = 'draft'`. Existence checks use
`sudo().search_count(..., limit=1)` with a comment: integrity predicates must see drafts the caller
cannot read, and they return only a boolean. Each guard locks before checking.

| Hook (in ngo_expenses) | Blocks when | Lock taken first |
|---|---|---|
| `ngo.grant._transition` for `action == "close"` | the grant has a blocking draft | `ngo.funding.policy._lock_parents(grants=self.ids)` |
| `ngo.project.grant.allocation._decide` for `cancel`/`return` of an **approved** allocation | a blocking draft has the same grant and project | `self._lock()` |
| `ngo.grant.write` with `company_id` or `currency_id` | the grant has a blocking draft | `_lock_parents(grants=self.ids)` |
| `ngo.grant.write` with `start_date` or `end_date` | a grant-only blocking draft would fall outside the new period (project-linked drafts sit in the allocation window, which NGO-11 keeps inside the grant period) | `_lock_parents(grants=self.ids)` |

Each guard raises `UserError` naming the action and telling the user to delete or resolve the draft
expense requests first; it lists no amounts or requester names. All other grant, project, allocation
and category behaviour is unchanged.

### 2.6 Related-record change policy

| Change elsewhere | Effect | Mechanism |
|---|---|---|
| Grant closed | Refused while drafts exist | Guard (§ 2.5) |
| Allocation (approved) cancelled or returned to draft | Refused while drafts on that grant/project exist | Guard |
| Grant company or currency (legacy or allocation-free grants) | Refused while drafts exist | Guard; NGO-11 additionally freezes them once allocations exist |
| Grant period edited (legacy grants only) | Refused if a grant-only draft would fall outside | Guard |
| Grant/project period edited with allocations | Allocation window re-validated by NGO-11, so linked drafts stay inside | NGO-11 |
| Project company or NGO scope | Impossible once allocations exist (required for a project-linked draft) | NGO-11 |
| Allocation amount/dates/endpoints while approved | Impossible | NGO-11 |
| Project archived | Drafts keep it; no effect on validity | No new behaviour; noted for submission phase |
| Category archived | Drafts keep it and stay editable; cannot be newly selected | B7 |
| Requester deactivated or loses the group | Drafts remain; managers edit or delete them | B5 |
| Allocation or grant amount reduced | No effect: drafts do not reserve or consume funding | Business rule |

### 2.7 Concurrency

Invariant: *a draft never exists on a closed grant, on a project whose allocation is not approved,
or with company/currency/date that disagrees with its grant.* Every operation that can break it
takes overlapping rows in NGO-11's lock order:

- expense create locks the grant, the project (if any) and their allocations, and bumps the grant
  and project revisions;
- grant close and grant identity/period edits lock the grant (and its allocations' parents);
- allocation cancel/return locks the allocation, its grant and project.

Whichever transaction locks second either waits and then fails its repeatable-read check with a
serialization error (Odoo retries it, and the retry sees the committed draft or the closed grant),
or it waits and then sees the new state on retry. Neither interleaving can commit both a new draft
and a funding change that orphans it. scripts/check_ngo_expense_concurrency.py, modelled on
`scripts/check_ngo_project_concurrency.py`, proves this with independent committed cursors for:
create vs grant close; create vs allocation cancel; create vs allocation return; create vs grant
currency change on a legacy grant. For each race it asserts that exactly one side wins and the
invariant holds after both finish. The script runs in CI after the Odoo tests.

Cost accepted: expense creation bumps `ngo_funding_revision` on its grant and project, so concurrent
funding edits on the same grant may retry once.

## 3. Findings resolution

Revision 3 findings 1–10 stay resolved in design. Review findings of 2026-11-20:

| # | Finding | Resolution | Tests |
|---|---|---|---|
| R1 | Grant lifecycle behaviour is a product decision | Decided B4 = block; implemented as guards § 2.5 | `test_expense_funding_guards` module |
| R2 | Authorization against the real engine | Semantics from Odoo 20 source; tests cover direct reads, aggregates, batches, multi-group and multi-company users | § 5 permissions rows |
| R3 | Guard race | Guards and expense create share NGO-11's lock protocol (§ 2.7); two-transaction script for four races | scripts/check_ngo_expense_concurrency.py |
| R4 | Related-record updates | Exhaustive table § 2.6; each row is a guard, an NGO-11 invariant or a recorded decision | § 5 guard and policy rows |
| R5 | Business decisions open | Answered, § 4 | — |

## 4. Business decisions (answered 2026-11-20)

| ID | Decision | Answer |
|---|---|---|
| B1 | Expenses must go through an approved allocation? | **No: grant-only expenses allowed**; when a project is given, an approved allocation for (grant, project) is required |
| B2 | Requester visibility | Own requests only |
| B3 | Budget line required for (allocation, category)? | Not required |
| B4 | Funding stops while drafts exist | **Block** grant close and allocation cancel/return (and identity/period edits that would invalidate drafts) |
| B5 | Managers delete others' drafts; orphaned drafts | Yes; managers handle them |
| B6 | Requester access to grants/projects/allocations | **Inherit Grant Viewer + NGO Project Viewer** |
| B7 | Archived categories on existing drafts | Kept, still editable |

Earlier decisions: only active grants; category editable in draft; requester is always the
authenticated creator; managers may edit all drafts.

Consequence to note for later phases: under B4 a forgotten draft blocks closing a grant until a
requester or manager deletes it. Submission/approval work should add a way to resolve drafts in bulk.

## 5. Test matrix

All in addons/ngo_expenses/tests/ unless stated; names follow AGENTS.md; real non-admin users from
`new_test_user`. Fixture `ExpenseCase(FundingCase)`: users `requester`, `other_requester`
(company A), `requester_b` (company B), `requester_ab` (companies A and B), `expense_manager`
(company A), `requester_grant_approver` (requester + `ngo_grants.group_grant_approver`); in `setUp`
an active grant, project, approved allocation and a category created as `grant_manager`; a legacy
active grant (created with `legacy_approval`) for identity/period guard tests; fixed dates, never
`today()`.

| Module | Test | Expect |
|---|---|---|
| test_expense_rules | `test_amount_when_zero_negative_nan_inf_bool_or_missing_rejects` | ValueError |
| test_expense_rules | `test_date_when_missing_incomplete_period_or_outside_rejects_and_bounds_accept` | as named |
| test_expense_request | `test_expense_when_grant_only_draft_created_derives_company_currency` | saved, no project |
| test_expense_request | `test_expense_when_project_with_approved_allocation_created_succeeds` | saved |
| test_expense_request | `test_expense_when_project_without_approved_allocation_rejects` | ValidationError (none, draft, cancelled) |
| test_expense_request | `test_expense_when_grant_draft_submitted_or_closed_rejects` | ValidationError |
| test_expense_request | `test_expense_when_grant_has_no_company_or_incomplete_period_rejects` | ValidationError |
| test_expense_request | `test_expense_when_requester_edits_own_draft_fields_succeeds` | saved |
| test_expense_request | `test_expense_when_grant_project_or_derived_field_changed_rejects` | UserError, unchanged |
| test_expense_request | `test_expense_when_derived_fields_or_spoofed_requester_passed_on_create_rejects` | AccessError |
| test_expense_request | `test_expense_when_state_set_on_create_or_written_rejects` | UserError |
| test_expense_request | `test_expense_when_category_other_company_or_archived_rejects` | ValidationError |
| test_expense_request | `test_expense_when_category_archived_existing_draft_stays_editable` | B7 |
| test_expense_request | `test_expense_when_amount_invalid_or_below_precision_rejects_create_and_write` | ValidationError, unchanged |
| test_expense_request | `test_expense_when_date_outside_grant_or_allocation_window_rejects_and_bounds_accept` | as named |
| test_expense_request | `test_expense_when_required_field_missing_rejects` | ValidationError per field |
| test_expense_request | `test_expense_when_batch_create_contains_one_invalid_creates_none` | no rows |
| test_expense_request | `test_expense_access_when_loaded_contains_draft_only_restriction` | row present |
| test_expense_funding_guards | `test_grant_close_when_draft_exists_rejects_and_after_delete_succeeds` | UserError, then closed |
| test_expense_funding_guards | `test_allocation_cancel_or_return_when_linked_draft_exists_rejects` | UserError, state unchanged |
| test_expense_funding_guards | `test_allocation_cancel_when_only_grant_only_drafts_exist_succeeds` | cancelled |
| test_expense_funding_guards | `test_grant_company_or_currency_change_when_draft_exists_rejects` | UserError (legacy grant) |
| test_expense_funding_guards | `test_grant_period_change_when_grant_only_draft_falls_outside_rejects_and_inside_succeeds` | as named |
| test_expense_funding_guards | `test_guard_when_requester_cannot_read_blocking_draft_still_blocks` | UserError for grant manager who cannot read the draft |
| test_expense_permissions | `test_expense_when_requester_reads_foreign_request_directly_rejects` | `browse(id).read()` → AccessError |
| test_expense_permissions | `test_expense_when_requester_searches_counts_or_groups_sees_only_own` | `search`, `search_count`, `read_group` exclude foreign rows |
| test_expense_permissions | `test_expense_when_requester_batch_writes_or_deletes_mixed_ownership_rejects_all` | AccessError, no row changed or deleted |
| test_expense_permissions | `test_expense_when_requester_also_grant_approver_still_sees_only_own` | grant roles do not widen scope |
| test_expense_permissions | `test_expense_when_manager_edits_or_deletes_foreign_drafts_succeeds` | saved / deleted, batch included |
| test_expense_permissions | `test_expense_when_manager_changes_requester_rejects` | AccessError |
| test_expense_permissions | `test_expense_when_company_b_requester_or_manager_reads_company_a_rejects` | hidden; direct read AccessError |
| test_expense_permissions | `test_expense_when_multi_company_requester_selects_only_a_hides_b` | hidden with `allowed_company_ids=[A]` |
| test_expense_permissions | `test_expense_when_portal_or_plain_employee_has_no_access` | AccessError on create and read |
| test_expense_permissions | `test_expense_when_requester_orphaned_manager_can_edit_and_delete` | B5 |
| test_expense_permissions | `test_expense_when_requester_reads_grant_project_and_allocation_succeeds` | B6 (a) |
| test_expense_budget_neutrality | `test_expense_when_created_edited_and_deleted_leaves_funding_unchanged` | snapshot equal |
| scripts/check_ngo_expense_concurrency.py | create vs grant close; vs allocation cancel; vs allocation return; vs legacy grant currency change | exactly one wins; invariant holds |

Budget-neutrality snapshot (as `grant_manager`, after `invalidate_all()`): grant
`ngo_allocated_amount`, `ngo_remaining_amount`, `amount`; project `ngo_funded_amount`,
`ngo_remaining_amount`, `ngo_budget_amount`; allocation `amount`, `state`; `ngo.budget.line` count
and amounts. Create a grant-only and a project-linked request, each for the full available amount,
edit them, delete them; the snapshot must equal the baseline after each step. `ngo_funding_revision`
is excluded on purpose: it is a lock token that expense creation bumps (§ 2.7), not a budget figure.

## 6. Acceptance criteria

1. Requesters create and edit their own drafts, grant-only or project-linked; managers edit and
   delete any draft in their companies.
2. Invalid values and links (§ 5) are rejected with `ValidationError`; identity, grant, project,
   derived fields and state cannot be set or changed outside § 2.2.
3. Creating, editing or deleting a draft changes no grant, project, allocation or budget-line figure.
4. While a draft exists, its grant cannot be closed, its approved allocation cannot be cancelled or
   returned, and its grant's company, currency or period cannot change in a way that invalidates it;
   this holds under concurrent transactions.
5. Company isolation and own-only visibility hold for direct reads, searches, aggregates and batches.
6. `make quality` passes; on a **fresh** database
   `make test TEST_DB=<new db> ADDONS=ngo_grants,ngo_projects,ngo_expenses TEST_TAGS=/ngo_grants,/ngo_projects,/ngo_expenses`
   reports more than 176 tests with 0 failures; `make test-update` passes on a DB that first
   installed `ngo_grants,ngo_projects`; the concurrency script passes.

## 7. Not yet verified

Every test and script in § 5 (no code exists), `make quality`, `make test-update` and UI behaviour.

Fixture note: `legacy_approval` is an audit field that the ORM rejects on create and write (only the
`addons/ngo_grants/migrations/20.0.1.3.0/post-migrate.py` migration sets it). The legacy-grant
guard tests will therefore set it with one parameterized `UPDATE` in test setup, followed by
`invalidate_recordset()`, commented as simulating migrated data. Production code adds no such path.
