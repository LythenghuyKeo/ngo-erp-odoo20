# NGO-12: Budget categories and reporting dimensions

## Scope and authorization

Requester selected category model implementation plus documentation on 2026-11-12.
NGO-07 remains unverified. Existing NGO-06 local work is preserved; no persistent
database upgrade, merge or deployment is authorized or performed.

## Task breakdown and acceptance

| Task | Files / acceptance | Status |
|---|---|---|
| Inspect and design | `docs/design/ngo-12-budget-category-contract.md`: identifiers, dimensions, ownership, samples and provisional mappings | Prepared; awaiting agent design review |
| Implement | Domain rules, ORM category, ACLs, views, tests, manifest in existing grant addon | Pending |
| Verify | Static quality, disposable fresh-install and upgrade tests | Pending |
| Document and review | README, architecture, generated daily log and final code/security review | Pending |

## Verification

Running Odoo source version, SQL constraints, archive actions and native company ACL
examples inspected. Implementation checks are pending; no runtime behavior claimed yet.
