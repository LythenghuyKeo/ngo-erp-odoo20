# NGO-12: Budget Categories and Reporting Dimensions

**Status:** Approved for implementation — business sign-off pending  
**Date:** 2026-11-17  
**Issue:** [NGO-12 / #17](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/17)  
**Target:** Odoo 20 Community Edition  
**Module:** `ngo_grants`  
**Model:** `ngo.budget.category`

## 1. Purpose

Introduce company-scoped budget categories as reusable master data for future grant budgeting, expense classification, procurement, and financial reporting.

This implementation must follow Odoo 20 ORM conventions, OCA-style addon organization, multi-company security, database integrity, and upgrade-safe development practices.

A budget category represents the classification of an expenditure. It does not represent an allocation, transaction, financial balance, accounting account, or donor eligibility authorization.

## 2. Scope and existing evidence

### In scope

- Create the `ngo.budget.category` model.
- Add category access permissions and company restrictions.
- Implement code normalization and database constraints.
- Enforce immutable category identity.
- Support authorized archive and restore operations.
- Add list, form, search, and menu integration.
- Add automated ORM, security, and lifecycle tests.
- Document category examples and future ownership contracts.

### Out of scope

- Grant allocation and budget-line creation.
- Expense requests and budget reservations.
- Procurement and Accounting integrations.
- Account whitelists and posting enforcement.
- Currency conversion and financial calculations.
- Donor reports, exports, or snapshots.
- New project, period, or financial ledger models.

### Existing-system assumptions

The grant registry already includes donor, amount, currency, optional dates, and lifecycle information.

Grant Viewer and Grant Manager groups already exist and must be preserved.

The module currently depends on `base`. This task must not introduce dependencies on Accounting, Purchase, Project, or future NGO addons.

NGO-03 and NGO-04 contain proposed future integrations, not proof of implemented functionality. NGO-07 remains unverified.

The previously inspected Odoo source baseline was `20.0-20261015`, commit `49529f034a60e4e9838e08e0a5616e5f2f38c601`. Reconfirm the runtime baseline before implementation.

## 3. Category data contract

| Field | Type | Required | Rules |
|---|---|---|---|
| `code` | Char | Yes | Immutable, uppercase ASCII, 2–16 characters |
| `name` | Char | Yes | Trimmed, nonblank, editable |
| `description` | Text | Yes | Trimmed, nonblank, editable |
| `company_id` | Many2one → `res.company` | Yes | Defaults to current company, immutable |
| `active` | Boolean | Yes | Defaults to true, controls archival visibility |

### 3.1 Code identity

A valid code:

- Matches `^[A-Z][A-Z0-9_]{1,15}$`.
- Begins with an ASCII letter.
- Contains only uppercase ASCII letters, digits, and underscores.
- Is unique within its company, including archived records.
- Cannot change after creation.
- Cannot be recycled for another category.

For input normalization, trim surrounding ASCII whitespace and convert ASCII lowercase letters to uppercase. Reject unsupported characters rather than applying Unicode case folding.

A code must never be used without company scope as an external identifier.

Inside Odoo, relational references use the record ID.

### 3.2 Name and description

Both fields must be nonblank after trimming surrounding whitespace.

Editing their wording is permitted only when the classification's business meaning remains unchanged. A material change in classification meaning requires a new category code.

Names are display labels, not relational join keys.

### 3.3 Company assignment

Every category belongs to exactly one company.

No shared or company-neutral categories are permitted.

Creation with an explicitly supplied `company_id` must validate that the company is among the requesting user's enabled companies, even for RPC calls and imports.

A default company is not an authorization mechanism.

### 3.4 Archival lifecycle

Archiving must:

- Preserve category identity.
- Preserve historical references.
- Exclude the record from ordinary active-record searches.
- Never release commitments or change financial classifications.

Restoration must reuse the same record.

Hard deletion is prohibited through ordinary business operations. Legitimate module uninstall must remain possible under a controlled, verified framework path; no general-purpose context-based deletion bypass is permitted.

### 3.5 Duplication

Copying requires the caller to explicitly supply a new code.

The copy must remain within the same company unless the creation policy expressly permits a different enabled company.

Copied values must pass the same validation and authorization requirements as ordinary creation.

## 4. Data integrity and ORM enforcement

### 4.1 Database constraints

The database is authoritative for stored-data invariants.

Required constraints:

- Unique `(company_id, code)` across active and inactive records.
- Valid canonical code format.
- Nonblank normalized name.
- Nonblank normalized description.
- Required company identity.

Where an ORM field declaration already provides an appropriate database constraint, avoid unnecessary duplication.

A pre-insert ORM search is not sufficient to guarantee uniqueness under concurrent requests.

### 4.2 ORM operations

| Operation | Enforcement |
|---|---|
| `create()` | Normalize, validate fields, authorize company, call `super()` |
| `write()` | Reject explicit changes to code/company, enforce permissions and field validation |
| `unlink()` | Reject ordinary hard deletion |
| `copy()` | Require explicit new code; retain normal creation protections |
| `action_archive()` | Require Grant Manager authorization |
| `action_unarchive()` | Require Grant Manager authorization |
| Direct `active` write | Apply identical archive/restore authorization |

Explicit writes to `code` or `company_id` must be rejected even when the supplied value equals the existing value.

Use `@api.model_create_multi` for batch-safe creation.

Support multi-record operations without unnecessary `ensure_one()` restrictions.

Forbidden batch operations must fail atomically within the normal transaction.

Avoid recursive ORM overrides and preserve expected return values.

### 4.3 Error handling

Use standard Odoo exceptions and translatable messages.

Business validation failures should produce actionable errors without exposing unauthorized cross-company records.

Unexpected database or programming errors must not be silently converted into success.

### 4.4 Layering decisions

For this bounded master-data model, use Odoo's standard ORM, model methods, access controls, and constraints.

Do not introduce a generic repository interface, separate service framework, custom database abstraction, or duplicated domain entity.

Complex future financial logic belongs to its owning addon rather than accumulating inside `ngo.budget.category`.

## 5. Security contract

### 5.1 Access permissions

| User role | Read | Create | Edit | Archive/restore | Delete |
|---|---|---|---|---|---|
| Grant Viewer | Yes | No | No | No | No |
| Grant Manager | Yes | Yes | Yes | Yes | No |
| Ordinary internal user | No | No | No | No | No |
| Portal user | No | No | No | No | No |

Framework superuser privileges and uninstall behavior are separate from business-role permissions.

### 5.2 Record rules

Apply a global company restriction for the category model:

`company_id` must belong to the current user's enabled `company_ids`.

The rule must apply to read, create, write, and delete record-rule evaluation.

Keep the restriction effective for direct RPC, imports, and ordinary UI actions.

Do not add broad group ACLs merely to make the menu visible.

### 5.3 Authorization requirements

- Verify real-user ACL and record-rule behavior.
- Check explicit company assignments during creation.
- Protect both archive action methods and direct `active` writes.
- Verify users with multiple unrelated group memberships.
- Do not use `sudo()`, raw SQL, or context overrides to circumvent business security.
- Use `_check_company_auto` and `check_company` on appropriate future relational fields, without mistaking them for record-access authorization.

## 6. User interface requirements

Expose categories under:

**NGO ERP → Budget Categories**

Provide standard Odoo list, form, and search views.

The interface must:

- Show code and label clearly, for example `TRV — Travel`.
- Support search by code and name.
- Offer active/archived filters.
- Default to stable ordering by code and ID.
- Expose appropriate create/edit/archive controls based on user permissions.
- Keep historical archived records available to authorized users.

UI restrictions are usability controls, not security boundaries.

No custom JavaScript, controllers, or frontend framework is required for this task.

## 7. Sample category definitions

The following examples are documentation fixtures only. They are not automatically installed configuration and do not imply donor approval.

| Code | Name | Description |
|---|---|---|
| PER | Personnel | Staff salaries and employer costs attributable to the funded activity. |
| TRV | Travel | Activity travel, accommodation and permitted per diem costs. |
| EQP | Equipment | Durable equipment purchased for the funded activity; capitalization treatment requires finance approval. |
| SUP | Supplies | Non-medical consumables used to deliver the funded activity. |
| MED | Medical supplies | Clinical consumables and medicines; exclude general office supplies. |
| IND | Indirect costs | Donor-approved shared overhead charged through a manual budget line; no automatic percentage. |

Classify expenditures by funded purpose rather than product labels.

Category membership does not automatically establish donor eligibility, tax treatment, capitalization, or reimbursement authorization.

## 8. Future dimension ownership

These are architecture contracts for future issues, not part of the NGO-12 implementation.

| Concept | Source of truth | Proposed addon owner |
|---|---|---|
| Category | `ngo.budget.category` | `ngo_grants` |
| Grant | Existing `ngo.grant` | `ngo_grants` |
| Project | Extended `project.project` | `ngo_projects` |
| Funding allocation | `ngo.project.grant.allocation` | `ngo_projects` |
| Budget line | Allocation × category | `ngo_projects` |
| Expense request | Future request/funding split | `ngo_expenses` |
| Procurement and actuals | PO/accounting integration | `ngo_procurement` |
| Reporting period | Inclusive report start/end parameters | `ngo_reporting` |
| Financial report | Authorized read-only projections | `ngo_reporting` |

Dependency direction:

`ngo_projects` → `ngo_grants`

Future expense, procurement, and reporting addons consume the appropriate grant/budget contracts.

`ngo_grants` must not depend back on its consumers.

### Future relational integrity

Budget lines, allocations, expenses, and projects must enforce company consistency server-side.

New budget lines and new expense selections must reject inactive categories.

Existing obligations, historical entries, refunds, and reversals retain their original archived-category references.

Use restrictive deletion behavior for historical relational links.

## 9. Future financial and reporting contracts

NGO-03 proposes inclusive grant/project allocation eligibility dates and a common allocation currency.

NGO-04 proposes category budgets accumulated per allocation, rather than separate monthly category identities.

Report periods may be arbitrary donor date ranges and do not alter budget identity.

Actual expenditure must derive from accounting entries, not merely approved requests.

Future currency conversion must use explicit, dated exchange rates and stored converted amounts, avoiding retrospective recalculation when rates change.

Different currencies must not be summed without conversion.

Funding receipts belong to grant subtotals, not repeated category rows.

Commitments and availability must be identified by their effective run date when actuals use a different reporting cutoff.

Archiving a category must not alter historical financial totals.

Historical exported reports should be retained where exact past display labels are required. Immutable reporting snapshots remain outside this task.

All of these requirements require separate implementation and business approval.

## 10. Proposed module organization

```text
ngo_grants/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   └── budget_category.py
├── security/
│   ├── ir.model.access.csv
│   └── budget_category_security.xml
├── views/
│   └── budget_category_views.xml
├── tests/
│   ├── __init__.py
│   ├── test_budget_category.py
│   └── test_budget_category_security.py
└── readme/
    ├── DESCRIPTION.rst
    └── USAGE.rst
```

Existing files and conventions must be preserved; this tree shows only relevant additions.

Use standard Odoo manifest loading, model registration, XML views, and security data.

Keep implementation responsibilities compact and avoid overengineering.

## 11. Mandatory acceptance tests

### Identity and validation

- Valid and invalid codes.
- Lowercase ASCII normalization.
- Unsupported characters and incorrect length.
- Blank and whitespace-only name/description.
- Duplicate code within the same company.
- Same code across different authorized companies.
- Duplicate code when an archived record already exists.
- Concurrent inserts with one authoritative uniqueness failure.

### Lifecycle

- Immutable code and company.
- Same-value identity write rejection.
- Editing descriptive fields.
- Copy requires explicit new code.
- Archive and restore preserve identity.
- Hard deletion rejection.
- Archived records remain available for authorized historical reads.
- Controlled uninstall behavior does not rely on a broad permission bypass.

### Security

- Viewer read access only.
- Manager create/edit/archive/restore.
- Ordinary internal and portal access denial.
- Unauthorized archive and direct `active` writes.
- Cross-company read, search, create, write, and import denial.
- Mixed enabled-company behavior.
- Multiple-group permission combinations.
- Ordinary RPC behavior without `sudo()`.

### Batch and upgrade behavior

- Batch creation with valid and invalid inputs.
- Multi-record write and archive.
- Atomic rollback of forbidden batches.
- Fresh module installation.
- Upgrade with existing grant records preserved.
- Security and XML data load correctly.

Tests must use real non-admin users wherever authorization behavior is being verified.

## 12. Deployment and rollback

The category model is an additive change.

No existing grant rows may be backfilled, renamed, company-assigned, or otherwise migrated under this issue.

Before deployment:

1. Confirm the target Odoo 20 runtime and dependency compatibility.
2. Bump the addon version according to repository conventions.
3. Run automated tests on disposable databases.
4. Verify fresh installation and upgrade paths.
5. Back up the database and corresponding filestore together.
6. Deploy with the approved previous application version available for recovery.

For rollback, restore the matched pre-upgrade database and filestore with the corresponding previous application version.

Do not treat manual table deletion as a valid rollback.

The persistent production stack must not be upgraded during implementation verification.

## 13. Review and approval gates

### Technical gate — Approved contract

The implementation may proceed once development follows all requirements in this document.

The following are mandatory:

- Company authorization at creation.
- Mutation-path consistency.
- Database-backed invariants.
- Verified ACL and global record-rule security.
- Batch-safe ORM operations.
- Fresh-install and upgrade tests.

### Code review gate — Pending

A separate implementation review must check:

- Exact Odoo 20 API compatibility.
- No unauthorized ORM bypasses.
- Database constraints and race behavior.
- Correct model, security, and view registration.
- No unexpected changes to existing grant behavior.
- No unnecessary cross-addon dependencies.
- Maintainable tests and understandable errors.

### Business gate — Pending

Finance, grants, and reporting owners must approve:

- Category names and classification guidance.
- Donor-specific expense eligibility.
- Future allocation/budget ownership.
- Any future accounting account whitelist.
- Reporting and audit requirements.

NGO-07 must be independently verified before implementing expense reservations or funding splits.

## 14. Final decision

**Decision: APPROVED FOR IMPLEMENTATION**

The NGO-12 category registry is accepted as an independent, company-scoped master-data component.

The scope is deliberately limited to category identity, classification metadata, lifecycle, access control, and future integration contracts.

No financial posting, budget reservation, allocation, or reporting functionality is authorized by this approval.

**Implementation principle:** All business invariants must be enforced through authoritative server-side boundaries, and alternative mutation paths must satisfy the same rules.

**Outstanding approval:** Finance and grants business sign-off before operational use.