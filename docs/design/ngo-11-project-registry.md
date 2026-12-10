# NGO-11: Project registry and grant allocations

## Scope

On 2026-11-08 the requester authorized, despite issue #16's original exclusion: full
allocations, separate NGO Project Viewer and Manager roles (managers edit assigned
projects), and a separate Funding Approver role with self-approval allowed.

Project activation is deferred. This phase gives registry records and allocations, not
spending authority. All NGO projects stay Draft. Archive and restore change visibility
only. Later lifecycle work must implement NGO-07's activation prerequisites first.

Legacy grants may stay without a company until a Grant Manager assigns one. This amends
NGO-07, which required a full company mapping before install. Such grants stay readable
under their grant roles but cannot be allocated. No installer-company guess is applied.

## Model

Extend native `project.project` in a new `ngo_projects` addon that depends on `project`
and `ngo_grants`. Reuse `name`, `description`, `user_id`, `date_start`, `date`,
`company_id`, `currency_id`, `active` and `account_id`. Add `is_ngo_project`, a normalized
`ngo_code`, protected `ngo_state`, `ngo_budget_amount`, and restricted allocation and
total fields. Normal projects keep native behavior, with no NGO code or funding.

## Identity and integrity

- Codes are stripped, uppercased and unique per company, archived included.
- Every NGO project needs a code and an explicit company. Manager and dates are optional
  for a Draft without funding.
- Non-superuser Managers create and edit only assigned projects. An assigned manager must
  be an active internal NGO Project Manager allowed in the project's company.
- Copies need a supplied new code, start Draft, and carry no allocations or history.
- Once any allocation exists, converting back to an ordinary project or changing company
  is blocked.
- New grants get their explicit or current company on create, not from a field default, so
  history is not backfilled. Company is nullable only for legacy rows. False company
  defaults are rejected on new and copied grants, and an assigned company is never cleared.
  Grant Managers assign legacy companies explicitly.
- Shared donors are allowed. A company-owned donor must match the grant company. Company
  restrictions apply even to users with several companies.

## Roles

| Role | Rights in allowed companies |
|---|---|
| NGO Project Viewer | Read NGO projects, grant references, allocations, decision history |
| NGO Project Manager | Viewer, plus create and edit assigned NGO projects and prepare their draft allocations |
| Funding Approver | Viewer, plus decide and amend allocations. No project-edit or grant-approval right |
| Existing Grant Manager or Approver | Existing grant rights with company checks. No funding authority |
| Native Project Administrator, employee, portal | Native non-NGO behavior. No NGO access without an NGO role |

Viewer implies Grant Viewer and native Project User, not Project Administrator or Grant
Manager. Manager implies Viewer. Funding Approver implies Viewer only.

- Use Odoo 20 no-group `ir.access` restrictions (ANDed with all group permissions) for NGO
  read, create, write and delete limits, plus company restrictions. A narrower group
  permission alone cannot override native Project Administrator rights.
- Financial fields use NGO Viewer field groups. No finance data goes in native project
  chatter. Decisions use a restricted event model. No portal access to allocation or
  history models.
- NGO project and task tokens cannot be supplied or minted, and conversion clears old
  ones. The native portal controller's token fallback must first pass the original user's
  NGO read access, and the collaborator sharing check restores the original UID even when
  called from `sudo`. Ordinary Project and Task tokens are unchanged, covered by HTTP tests.

## Allocation lifecycle

`ngo.project.grant.allocation` has restricted grant and project endpoints (unique per pair
in all states), a positive finite currency-rounded amount, inclusive start and end dates,
derived company and currency, and server-managed state and audit fields. Endpoints must be
explicit and share company and company currency. Parent dates must exist and contain the
window, even for a Draft. Foreign-currency awards stay valid grants but cannot be allocated.

States: Draft to Approved or Cancelled. Approved to Draft or Cancelled. Cancelled to Draft.

- Only Funding Approvers decide, or amend an approved record. Return and cancellation need
  a reason.
- Endpoints never change. To replace an unused draft link, delete and recreate it. Only
  never-decided Drafts can be deleted. All other history is kept.
- Imports, context, create and write cannot set state, approval data, history or derived
  company and currency. No context flag authorizes a bypass.

Approval needs an Active grant, a non-archived NGO project, and room within both the grant
award and project budget. Closing a grant keeps approved allocations but blocks new
approvals. Archiving keeps links and totals. Later expense and category-budget addons
must add obligation checks before amendments or cancellations can release consumed funds.

## Decision events

Each approval, cancellation and return appends a server-only `ngo.project.grant.event`
with actor, time, reason, and snapshots of amount, currency and dates. Capture the original
`env.uid` before the narrow privileged append. Keep every event and the ever-approved
record across returns and reapprovals. Public ORM create, write and delete on events are
forbidden. A narrow private `sudo` append creates the event in the same transaction as the
decision and returns no privileged data. Latest-actor and latest-time fields are only a
convenience.

## Parent updates and concurrency

One shared private lock helper flushes and locks rows, each set ordered by ID, in this
order: company, contact, analytic account, assigned user, then grants, projects,
allocations. It updates revision counters with parameterized SQL. Creation takes part
before any inverse link exists, so a company, donor, analytic or manager change cannot
race a first association. Company-level locking serializes funding changes within a
company. Finer locking is a later optimization, not a weaker rule.

The counter update forces a whole-request retry for stale sibling approvals under
repeatable-read isolation. Invalidate caches after the SQL. Models never commit.

The protocol runs before every allocation create, edit, decision and delete, and before
relevant parent amount, date, company, currency and archive edits. Approved totals are
checked through narrow `sudo` reads and never returned through records the caller cannot
read. Visible totals are limited to NGO Viewers and include archived-parent links.

Freezes and guards:

- Grant donor and currency are frozen after the first approval. Grant company is frozen
  once linked. Company currency is frozen while any allocation history exists.
- Validate parent limit and date changes against all retained allocations.
- Guard donor and customer merges, donor company changes, analytic account company changes
  and company-currency changes, so native recomputation cannot alter funding identity.
- Validate manager membership changes from both the user side and the group side.
- The native analytic inverse skips redundant writes for NGO projects whose relations were
  already validated. Ordinary Project behavior stays native.
- No mixed-currency sums, no silent conversion. Use Odoo currency rounding.

## Migration and verification

A fresh install leaves ordinary projects ordinary, adds no allocations, and keeps existing
grant IDs, amounts, states and documents. Legacy grant company is NULL until a manager
assigns it on the grant form. No persistent upgrade is authorized. Before any separately
approved production migration, back up database and filestore together. Rollback restores
the matching pair with the old code.

Tests to add: pure rules, ORM, real-user permissions, cross-company, direct, default and
copy paths, archived history, parent updates, audit retention, and independent-transaction
capacity. CI must run both addons on fresh install and update, and rehearse adding
`ngo_projects` to a baseline database with ordinary projects and grants.

Local Docker is unavailable, so CI must inspect the pinned container source. An official
Project source reference matches the checksum NGO-07 inspected (SHA256
`5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517`). It confirms native
date normalization, company dependencies and copy behavior. Other references stay
unverified until checked in the real image.
