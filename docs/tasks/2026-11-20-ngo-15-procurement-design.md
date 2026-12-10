# NGO-15 — Procurement and Financial Integration Design

**Issue:** LythenghuyKeo/ngo-erp-odoo20#20
**Branch:** docs/ngo-15-procurement-design
**Type:** Design only
**Status:** Pending architecture review

## Scope

Design the integration between NGO expense requests, purchase orders, vendor bills, payments, and budget commitments.

**Design:** `docs/design/ngo-15-procurement-financial-integration.md`

## Decisions

- Future addon: `ngo_procurement`.
- Dependencies: `purchase`, `account`, `ngo_expenses`, `ngo_projects`.
- One NGO commitment ledger record per funded PO line.
- Preserve native Odoo analytic distribution.
- Reuse `ngo.funding.policy` for concurrency control.
- Preserve existing NGO-11–14 behavior.
- Align budget accounting with NGO-04.

## Verification

- Odoo source inspection reported for version `20.0-20261015`.
- Financial invariants and lifecycle scenarios documented.
- Architecture review not yet approved.
- No implementation tests executed for this design issue.

## Follow-up

- [ ] Obtain required finance decisions.
- [ ] Complete architecture review.
- [ ] Reconcile NGO-04 and NGO-15 documentation.
- [ ] Implement expense request approval workflow.
- [ ] Implement approved budget lifecycle and concurrency safeguards.
- [ ] Implement `ngo_procurement` in a separate issue.
