# NGO-11: Project registry and grant allocations

## Approved scope and phased contract amendment

On 2026-11-08 the requester authorized full allocations despite issue #16's
original exclusion, separate NGO Project Viewer/Manager roles, manager edits to
assigned projects, and a separate Funding Approver role with self-approval allowed.
Project activation remains deferred: this phase supplies registry records and
funding allocations, not expenditure authority. All NGO projects remain Draft;
archive/restore changes visibility only. The later lifecycle feature must implement
NGO-07's activation prerequisites before permitting Active/On Hold/Closed/Cancelled.

The requester also authorized legacy grants to remain company-unassigned until a
Grant Manager explicitly assigns their company. This amends NGO-07's requirement
to block installation without a complete historical company mapping. Companyless
legacy grants remain readable under their existing grant roles but cannot be
allocated. No installer-company guess is applied to existing grants.

Extend native `project.project` in a new `ngo_projects` addon depending on `project`
and `ngo_grants`. Reuse name, description, user_id, date_start/date, company_id,
currency_id, active and account_id. Add is_ngo_project, normalized ngo_code,
protected ngo_state, ngo_budget_amount and restricted allocation/totals fields.
Normal projects retain their native behavior and have no NGO code/funding.

## Identity, integrity and permissions

Codes are stripped/uppercased and unique by company, including archived records.
Require a code and explicit company for every NGO project; keep manager/dates
optional for a funding-free Draft. Non-superuser Managers create/modify only their
assigned projects. Any assigned manager must be an active internal NGO Project
Manager allowed in the project's company. Copies/templates require a supplied new
code, start Draft, and never carry allocations or funding history. Conversion back
to ordinary Project or company change is blocked once any allocation exists.

New grants get their explicit/current company on create, not a field default that
would backfill historical rows. Grant company is nullable for legacy migration
only; reject false company defaults on new/copy records and never clear an assigned
company. Ordinary Grant Managers assign legacy ownership explicitly. Shared donors
are allowed, company-owned donors must match the grant company. Company domain
restrictions apply even if the actor has access to several companies.

| Role | Rights in allowed companies |
|---|---|
| NGO Project Viewer | Read NGO projects, grant references, allocations and decision history |
| NGO Project Manager | Viewer + create/edit assigned NGO projects and prepare their draft allocations |
| Funding Approver | Viewer + decide/amend allocations across allowed companies; no implicit project-edit or grant-approval role |
| Existing Grant Manager/Approver | Existing grant rights, with company/integrity checks; no implicit funding authority |
| Native Project Administrator, employee, portal | Native non-NGO behavior; no NGO access without an explicit NGO role |

Use Odoo 20 no-group ir.access restrictions (AND with all group permissions) for
NGO read/create/write/delete boundaries, plus company restrictions. Merely adding
a narrower group permission cannot override native Project Administrator rights.
NGO Viewer implies the existing Grant Viewer and native Project User roles, not
Project Administrator or Grant Manager. Manager implies NGO Viewer; Funding
Approver implies NGO Viewer only. Financial fields have NGO Viewer field groups. No finance data is tracked on
native project chatter; allocation decisions use a dedicated restricted event model.
No portal grants to allocation/history models. NGO project/task tokens cannot be
supplied or minted; conversion clears historical tokens. The native portal
controller's token fallback must first pass original-user NGO read access, and the
collaborator sharing check restores the original UID even when called from sudo.
Ordinary Project/Task token behavior is preserved and covered by HTTP tests. Test combined native and NGO roles.

## Allocation lifecycle and audit

`ngo.project.grant.allocation` has restricted grant/project endpoints, unique per
pair across all states, positive finite currency-rounded amount, inclusive
start/end dates, derived company/currency and server-managed state/audit fields.
Only explicit same-company, same-company-currency endpoints can be linked; parent
dates must exist and contain the allocation window, even for a Draft allocation.
Foreign-currency awards remain valid grant records but cannot be allocated.

States: Draft → Approved/Cancelled; Approved → Draft/Cancelled; Cancelled → Draft.
Only Funding Approvers decide or amend previously approved records. A reason is
required for return/cancellation. Endpoints never change; replace an unused draft
association by deleting/recreating it. Only never-decided Draft rows may be deleted.
All other history is retained, including cancellations and return-to-draft records.
Imports/context/create/write cannot set state, approval metadata, history or related
company/currency fields. No client context flag authorizes a bypass.

Approval requires an Active grant, a non-archived NGO project, and capacity within
both the grant award and project budget. Grant closure does not erase approved
allocations; no new approval is possible from a non-active grant. Archiving keeps
links and totals. Later expense/category-budget addons must provide obligation
checks before amendments/cancellations can release consumed funding; no downstream
obligation models exist on the baseline. Project activation/spending remains blocked.

Append a server-only `ngo.project.grant.event` for approval, cancellation and return,
including actor/time, reason and amount/currency/date snapshots. Capture the
original env.uid before the narrow privileged append; preserve every decision
event and ever-approved retention across returns/reapprovals. Event create/write/
delete is forbidden through public ORM entry points. A narrow private sudo append
creates trusted events atomically with decisions and returns no privileged data.
Earlier approval events survive every reapproval; latest actor/time fields are
convenience data rather than the complete history.

## Parent updates and concurrency

One shared private lock helper flushes and locks mutable source identity rows
(company → contact → analytic account → assigned user), then grants → projects → allocations,
each ordered by ID, and updates source/parent revision counters with parameterized
SQL. Creation also participates before any inverse link exists; a company/donor/
analytic/manager mutation cannot race a first association through an empty search.
The conservative company-row synchronization serializes funding mutations in a
company; finer-grained concurrency is a later optimization, not a weakened invariant.
The update is necessary under Odoo repeatable-read isolation to force whole-request
retry for stale sibling approvals. Invalidate caches after SQL; no model commits.
Every allocation create/edit/decision/delete and relevant parent amount/date/
company/currency/archival edit uses this protocol before mutation. Complete
approved totals are checked through narrow sudo integrity reads, never returned
through records the caller cannot read. Computed visible totals are restricted to
NGO Viewers and include archived-parent links.

Freeze grant donor/currency after first allocation approval, and grant company
once linked. Validate parent limits/date changes against all retained allocations.
Guard donor/customer merging, donor company changes, analytic account company changes and
company-currency changes so native dependency recomputation cannot alter funding
identity. Validate both user-side and group-side manager membership changes. Native
analytic inverse skips redundant writes for NGO projects whose explicit relations
were already validated; ordinary Project inverse behavior remains native. Freeze company currency while any allocation history exists. No mixed
currency sums or silent conversion. Use Odoo currency rounding/comparison.

## Migration and verification

Fresh installation leaves ordinary projects ordinary, adds no allocations and
preserves existing grants/IDs/amounts/states/documents. Legacy grant company is
NULL; managers assign it through the normal grant form before linking. No persistent
upgrade is authorized. Back up DB and filestore together before any separately
approved production migration; rollback restores the matching pair with old code.

Add pure-rule, ORM, real-user permission, cross-company, direct/default/copy,
archived-history, parent-update, audit-retention and independent-transaction
capacity tests. CI must run both addons on fresh install and update and rehearse
adding ngo_projects to a baseline database with existing ordinary projects/grants.
Inspect the actual pinned container source in CI; local Docker is unavailable.
An official Project source reference matching NGO-07's previously inspected
container checksum is available (SHA256
5afc68a8064e25935028b00122c379b02de5e1eaafd294e4386b3f9092cdd517).
It confirms native date normalization, company dependencies and copy behavior;
other source references remain unverified until inspected in the actual image.
