# NGO-21 Grant budget availability

## Budget approval

Funding Approvers approve draft lines that belong to approved allocations they
can access. Approval records the actor and server time. New lines start in
draft. An approved or closed line keeps its amount and approval evidence.

Budget lines inherit their allocation's company, project, grant and currency.
Read access follows both the allowed companies and the parent allocation.
The sum of configured budget lines can equal the parent allocation amount.
Budget line edits and allocation amount changes share the existing funding
lock so concurrent edits cannot pass the same ceiling independently.

The module upgrade adds nullable approval evidence to existing lines and
preserves their state and amount. Review any legacy approved lines without
evidence before including them in availability. Rolling back the code does
not erase historic approval columns. Use a backup for a full database rollback.

## Later slices

The read-only calculation uses approved, evidenced budget lines and groups totals by currency.
Open exposure includes active expense reservations and commitments, excluding final closures.
Availability equals budget minus posted actuals minus open exposure and can be negative.
See the [financial reporting contract](ngo-16-financial-reporting-contract.md)
and [stage expectations](../examples/ngo-20-stage-expectations.csv).

Release and bill attribution are separate slices. For NGO-21, all recorded
tax counts as non-recoverable. Attribution still requires source evidence
linking the recorded tax amount to the bill line and an explicit
credit-to-original mapping. The calculation does not reserve funds.

### Commitment releases

Funding Approvers record a positive partial release or a zero-value final
closure, with a reason and the actor and time. Decisions share the allocation
lock. A final closure remains effective after later accounting changes.
Release records are append-only. Existing commitment ACLs are narrowed in
place during upgrade. Roll back with the matching database and filestore backup.

### Vendor bill attribution

A Funding Approver who can read the accounting and funding records links a
vendor expense line to one approved budget line. A credit requires an
explicit original attribution with the same vendor, funding and company.
The source line's recorded tax-inclusive total is the NGO-21 basis. Draft
and cancelled accounting lines contribute zero. Posted credits reduce
actuals. Purchase commitments use the recorded PO line total in the same
currency. A cancellation or retained final release makes open exposure zero.

The upgrade adds a new attribution table and recomputes commitment projections
from the linked purchase, bill and release records. Review any manually entered
legacy projection balances before upgrading outside a disposable database.

### Read-only service

NGO Project Viewers call `ngo.budget.availability.get_availability` for
their active company. optional grant, project, category and budget line ID lists intersect the result. Every budget is
selected under the caller's rights. Procurement and expense reservation extensions aggregate open
exposure and posted actual amounts only for those selected budget IDs. Line and available totals
can be negative. The service groups totals by currency and writes no records.
