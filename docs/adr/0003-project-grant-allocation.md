# ADR-0003: Reuse Project and allocate grants explicitly

**Status:** MVP defaults accepted by the requester on 2026-11-03; awaiting team review in
[PR #6](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/6). Implementation is proposed
separately in [PR #7](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/7) and needs its own
review before merge.
**Date:** 2026-11-03
**Issue:** [NGO-03 / #3](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/3)
**Design:** [NGO-03 project, donor, grant, and budget design](../design/ngo-03-project-grant-design.md)
**Resolves:** ADR-003 deferred in [architecture.md](../architecture.md#10-deferred-architecture-decisions-record-as-adrs)
for the project/grant relationship; programs and currency conversion remain open.

## Context

The existing grant registry and Odoo Project must support projects funded by multiple awards
and grants funding multiple projects, with funding ceilings.

## Decision

Extend `project.project`; retain `res.partner` and `ngo.grant`; introduce only
`ngo.project.grant.allocation` as the attributed association. Use conditional NGO requirements
and a controlled NGO lifecycle; retain standard stages/health. Start with a same-company,
same-currency funding envelope and one row per grant/project pair. Use existing analytics later
for cost attribution.

## Alternatives

A standalone NGO project duplicates native functions; either one-to-many direction loses a
required funding case; a plain many-to-many loses budget attributes. A second budget hierarchy
or per-category ledger is premature until categories, revisions, and accounting integration are
agreed.

## Consequences

Co-funding works without duplicating project identity; explicit amounts support donor/project
funding reports. Implementation must handle parent revalidation, financial permissions, locking,
company backfill, and protected workflow writes. Same-currency MVP intentionally blocks
cross-currency allocations. An explicit NGO lifecycle adds a field but avoids coupling funding
authorization to optional stage configuration or subjective health reports.
