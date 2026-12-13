# NGO-24: Grant Budget Overview

Issue: [#29](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/29).

## Scope

Add a read-only Odoo overview for approved budget lines, open commitments and active reservations,
posted actuals,
and available balances. Use the existing `ngo.budget.availability` service as the only
financial calculator. The report groups detail rows by grant, project, category, and currency,
and shows totals separately for each currency.

The UI filters by grant, project, and budget category for the active company. It displays the
current snapshot date; it does not accept a historical cutoff. The NGO-16 contract requires
`as_of` to equal the extraction date and does not provide historical balance reconstruction.
If historical reporting is required, revise that contract and define the source-history strategy
before extending this feature.

The headline measures are approved budget, open commitments, posted actuals, and available:

```text
Available = Approved budget - Posted actuals - Open commitments
```

Negative available balances remain negative. Values are never combined across currencies.
An empty result is displayed as no matching approved budget lines, not as a zero balance.
Award, allocation, paid, received, Excel export, and currency conversion are outside this scope.

## Odoo design

Add `ngo_reporting`, depending on `ngo_grants`, `ngo_projects`, and `ngo_procurement`. The
reporting addon provides a transient filter wizard, transient detail and currency-total rows,
standard Odoo form/list views, a menu under the NGO ERP root, and least-privilege access for
NGO Project Viewers.

Extend `ngo.budget.availability.get_availability` with an optional category ID filter. The
existing service remains responsible for role, record-rule, active-company, and approved-budget
selection. The reporting wizard calls the service as the current user, reads labels only for
returned budget lines under normal access, and does not use `sudo()` or write financial records.
The existing narrow aggregation in `ngo_procurement` continues to provide open and actual
amounts after authorized budget lines have been selected.

The snapshot date and active company are display values, not client-controlled filters. A
report refresh replaces only the caller's transient output rows. No persistent financial model
or source record is added or changed.

## Security and integrity

- The menu and transient model access are limited to `ngo_projects.group_ngo_project_viewer`.
- Direct calls must still pass through the availability service's server-side role and company
  checks; view visibility and filter domains are not authorization boundaries.
- Grant, project, and category IDs are validated by the service and intersect with its approved
  budget and active-company domain.
- Result rows preserve currency identity. The UI must not sum monetary fields across currencies.
- No matching data is presented as an empty result, not fabricated zeros.

## Upgrade and rollback

The new addon introduces transient models and views only; it adds no persistent financial fields
and requires no data backfill. Uninstalling the reporting addon removes its transient report
tables and UI without changing budget, commitment, or accounting records. Existing NGO-16
contract data and NGO-21 financial records are unchanged.

## Verification

Test category-filter intersections, per-currency totals, NGO-20 fixture reconciliation, empty
results, active-company isolation, non-viewer denial, and that source financial records remain
unchanged. Run the new addon and its dependencies on a disposable database, then run `make
quality` and `make docs-check`.
