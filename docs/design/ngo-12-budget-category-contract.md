# NGO-12: Budget Categories

**Status:** Approved for implementation. Business sign-off pending.
**Issue:** [NGO-12 / #17](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/17)
**Addon:** `ngo_grants` **Model:** `ngo.budget.category`

## 1. Purpose

A budget category says what kind of cost an expense is. It is reusable master data for future
budgets, expenses, procurement and reports. It is not an allocation, a transaction, a balance, an
accounting account or a donor eligibility rule.

## 2. Scope

In scope: the model, its access rules and company restriction, code rules and constraints, archive
and restore, list/form/search views and menu, and tests.

Out of scope: allocations and budget lines, expense requests and reservations, Procurement and
Accounting links, currency conversion, donor reports and snapshots, new project or period models.

Assumptions:

- Grant Viewer and Grant Manager groups already exist and stay as they are.
- `ngo_grants` depends only on `base`. Add no dependency on Accounting, Purchase, Project or other
  NGO addons.
- NGO-03 and NGO-04 are plans, not working features. NGO-07 is not yet verified.
- Recheck the Odoo runtime before coding. It was last checked against `20.0-20261015`.

## 3. Data contract

| Field | Type | Required | Rules |
|---|---|---|---|
| `code` | Char | Yes | Never changes. Uppercase ASCII, 2-16 characters |
| `name` | Char | Yes | Trimmed, not blank, editable |
| `description` | Text | Yes | Trimmed, not blank, editable |
| `company_id` | Many2one `res.company` | Yes | Defaults to current company, never changes |
| `active` | Boolean | Yes | Defaults to true |

**Code.** Must match `^[A-Z][A-Z0-9_]{1,15}$`. It is unique per company, archived records included,
and is never reused. Input is trimmed and lowercase ASCII becomes uppercase. Other characters are
rejected, with no Unicode case folding. Never use a code without its company as an external
identifier. Inside Odoo, link by record ID.

**Name and description.** Reword them only if the meaning stays the same. A real change of meaning
needs a new code. Names are labels, not join keys.

**Company.** Every category has exactly one company. There are no shared categories. On create, an
explicit `company_id` must be one of the user's enabled companies, for RPC and imports too. A
default company is not an authorization check.

**Archive.** Archiving keeps the record and its history, hides it from normal searches, and changes
no financial classification. Restoring reuses the same record. Normal operations cannot delete a
category, but module uninstall must still work through the standard framework path. No context flag
may bypass this.

**Copy.** The caller must give a new code. The copy stays in the same company unless creation rules
allow another enabled company, and passes the same checks as a create.

## 4. Integrity and ORM rules

The database has the final say. A search before insert does not stop concurrent duplicates.

Constraints: unique `(company_id, code)` (active and archived), valid code format, non-blank name
and description, required company. Do not repeat a constraint the field already creates.

| Operation | Rule |
|---|---|
| `create()` | Normalize, validate, check company access, call `super()`. Use `@api.model_create_multi` |
| `write()` | Reject any explicit `code` or `company_id`, even with the same value |
| `unlink()` | Reject ordinary deletion |
| `copy()` | Require a new code |
| `action_archive()`, `action_unarchive()`, direct `active` write | Grant Manager only |

Multi-record operations work without `ensure_one()`. A forbidden batch fails as a whole. Use
standard, translatable Odoo exceptions with useful messages that do not reveal records of other
companies. Never turn unexpected database errors into success. Use plain ORM: no repository layer or
service framework. Future financial logic belongs in the addon that owns it.

## 5. Security

| Role | Read | Create | Edit | Archive/restore | Delete |
|---|---|---|---|---|---|
| Grant Viewer | Yes | No | No | No | No |
| Grant Manager | Yes | Yes | Yes | Yes | No |
| Internal user, portal user | No | No | No | No | No |

- A global company restriction covers read, create, write and delete: `company_id` must be in the
  user's enabled `company_ids`. It holds for RPC, imports and the UI.
- Add no broad group access just to show the menu.
- Do not use `sudo()`, raw SQL or context overrides to get around business security.
- Use `_check_company_auto` and `check_company` on future relational fields. They do not replace
  access checks.

## 6. User interface

Menu **NGO ERP -> Budget Categories**, with standard list, form and search views. Show code and
name together (`TRV - Travel`), search by both, filter active and archived, and order by code then
ID. Show controls by permission; this is for usability, not security. No custom JavaScript or
controllers.

## 7. Sample categories

Documentation examples only. They are not installed and do not mean donor approval. Classify by
funded purpose, not product label. A category alone does not decide donor eligibility, tax
treatment, capitalization or reimbursement.

| Code | Name | Description |
|---|---|---|
| PER | Personnel | Staff salaries and employer costs for the funded activity |
| TRV | Travel | Activity travel, accommodation and permitted per diem |
| EQP | Equipment | Durable equipment; capitalization needs finance approval |
| SUP | Supplies | Non-medical consumables |
| MED | Medical supplies | Clinical consumables and medicines; not general office supplies |
| IND | Indirect costs | Donor-approved shared overhead on a manual budget line; no automatic percentage |

## 8. Future work

Plans for later issues, not part of NGO-12.

| Concept | Source of truth | Addon |
|---|---|---|
| Category, grant | `ngo.budget.category`, `ngo.grant` | `ngo_grants` |
| Project, allocation, budget line | `project.project`, `ngo.project.grant.allocation`, allocation and category | `ngo_projects` |
| Expense request | Request and funding split | `ngo_expenses` |
| Procurement and actuals | Purchase order and accounting | `ngo_procurement` |
| Reporting | Start/end parameters, read-only projections | `ngo_reporting` |

Dependencies point one way: `ngo_projects` depends on `ngo_grants`, and `ngo_grants` never depends
on its consumers.

- Later models check company consistency on the server. New budget lines and expense choices reject
  inactive categories. History, refunds and reversals keep their archived category. Use restrictive
  deletion on historical links.
- NGO-03 proposes inclusive allocation dates and one currency per allocation. NGO-04 proposes
  category budgets per allocation, not per month. Report periods can be any donor date range and do
  not change budget identity.
- Actual spending comes from accounting entries, not approved requests.
- Currency conversion uses explicit, dated rates and stored converted amounts, with no recalculation
  when rates change. Never add different currencies without conversion.
- Funding receipts belong in grant subtotals, not on category rows. Commitments use their effective
  run date when actuals use another cutoff.
- Archiving a category never changes historical totals. Immutable report snapshots are not part of
  this task.

All of these need separate work and business approval.

## 9. Acceptance tests

Use real non-admin users for every authorization test.

- **Identity:** valid and invalid codes, lowercase normalization, bad characters, wrong length,
  blank or whitespace-only name and description. Duplicate code in one company fails. The same code
  works in different authorized companies. A duplicate of an archived code fails. Concurrent inserts
  give one uniqueness failure.
- **Lifecycle:** `code` and `company_id` are immutable, including same-value writes. Descriptive
  fields are editable. Copy needs a new code. Archive and restore keep identity, and archived
  records stay readable by authorized users. Hard delete is rejected, and uninstall works without a
  broad bypass.
- **Security:** viewer reads only. Manager creates, edits, archives and restores. Internal and portal
  users are denied. Unauthorized archive and direct `active` writes are denied. Cross-company read,
  search, create, write and import are denied, including mixed enabled companies and multiple
  groups. RPC works without `sudo()`.
- **Batch and upgrade:** batch create with valid and invalid rows, multi-record write and archive,
  full rollback of forbidden batches. Fresh install works. Upgrade keeps existing grants. Security
  and XML data load.

## 10. Deployment and rollback

The change only adds a model. Do not backfill, rename, assign companies to or migrate existing grant
rows.

1. Confirm the Odoo 20 runtime and dependencies. Bump the addon version.
2. Run tests on disposable databases, fresh install and upgrade.
3. Back up the database and filestore together. Keep the previous app version available.

To roll back, restore the matching database and filestore with the previous app version. Deleting
tables by hand is not a rollback. Do not upgrade the persistent stack during verification.

## 11. Approval gates

- **Technical: approved.** Mandatory: company check on create, same rules on every write path,
  database-backed constraints, verified ACLs and record rules, batch-safe ORM, fresh-install and
  upgrade tests.
- **Code review: pending.** Check Odoo 20 API use, no ORM bypasses, constraints and races, correct
  registration of model, security and views, no change to existing grant behavior, no extra
  dependencies, clear tests and errors.
- **Business: pending.** Finance, grants and reporting owners approve category names and guidance,
  donor expense eligibility, future budget ownership, any account whitelist, and reporting and audit
  needs.

NGO-07 must be verified before expense reservations or funding splits. Approval covers only the
category registry. It does not authorize posting, reservations, allocations or reporting.
