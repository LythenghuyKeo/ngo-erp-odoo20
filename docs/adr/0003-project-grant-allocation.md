# ADR-0003: Reuse Project and allocate grants explicitly

## Status

Accepted as the MVP default (2026-11-03, reconfirmed 2026-11-07). No allocation code is approved
yet. Team sign-off gates are listed in the
[NGO-07 contract](../design/ngo-07-grant-project-contract.md).

Resolves the project/grant part of the open decisions in
[architecture.md](../architecture.md#8-open-decisions). Programs and currency conversion stay open.

Design: [NGO-03 design](../design/ngo-03-project-grant-design.md).

## Context

A project can have several grants. A grant can fund several projects. Each link needs a funding
ceiling. We already have the grant registry (`ngo.grant`) and Odoo Project.

## Decision

- Extend `project.project`. Keep donors as `res.partner` and awards as `ngo.grant`.
- Add one model, `ngo.project.grant.allocation`: one row per project and grant pair, with an amount.
- Apply NGO rules only to NGO projects. Use a separate NGO lifecycle field. Keep standard stages
  and health updates.
- MVP: same company and same currency. Use the project's analytic account later for cost tracking.

## Alternatives

- **A new NGO project model.** Rejected. It copies what Odoo Project already does.
- **One grant per project, or one project per grant.** Rejected. Each loses a real funding case.
- **A plain many-to-many.** Rejected. It cannot hold an amount, a period or an approval.
- **A second budget hierarchy or a per-category ledger.** Rejected for now. Categories, revisions
  and accounting are not agreed yet (see [NGO-04](../design/ngo-04-grant-budget-reporting.md)).

## Consequences

- Co-funding works without duplicating projects. Explicit amounts support donor and project
  funding reports.
- The implementation must handle parent revalidation, funding permissions, locking, company
  backfill for existing grants, and protected workflow writes.
- The same-currency rule blocks foreign-currency allocations in the MVP. NGO-04 agrees: foreign
  currency on source documents does not allow foreign-currency allocations.
- The extra lifecycle field keeps funding approval independent of optional stages and health
  reports.
- NGO-04 refines the locking rule: it also updates the parent rows (see NGO-04 section 8).
- Funding-role mapping and the self-approval policy are still open.
