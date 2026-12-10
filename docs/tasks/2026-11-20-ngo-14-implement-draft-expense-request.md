# NGO-14 — Implement Draft Expense Request (task record)

**Date:** 2026-11-20  
**Task:** Implement expense request model, guards, security and tests per revision 5 of the design.  
**Status:** In progress

## Scope

Implement ngo_expenses addon with:
- `ngo.expense.request` model for draft expense requests
- Funding guards on grant close, allocation cancel/return, grant identity and period changes
- Access control groups and rules
- Security XML and CSV for role-based permissions
- 50+ test cases covering rules, permissions, guards and budget neutrality
- Concurrency script for independent-transaction race testing

New files: 18 (manifest, domain/models/security/views/tests files, concurrency script)  
Changed files: 2 (Makefile, .github/workflows/ci-cd.yml)

## Acceptance Criteria

✓ Requesters create and edit their own drafts  
✓ Managers edit and delete any draft  
✓ Invalid values and links are rejected  
✓ Creating/editing/deleting drafts changes no budget figures  
✓ Drafts block grant close, allocation cancel/return, identity and period changes  
✓ Company isolation and own-only visibility hold  
✓ `make quality` passes  
✓ `make test TEST_DB=<new db>` passes  
✓ `make test-update` passes  
✓ Concurrency script passes  

## Decisions Applied

| ID | Decision | Implementation |
|---|---|---|
| B1 | Grant-only expenses allowed | project_id optional; validation checks allocation when given |
| B2 | Requester visibility | own requests only (ir.access domain) |
| B3 | Budget line not required | no line creation |
| B4 | Block funding changes | four guards: close, cancel, return, identity/period edits |
| B5 | Managers delete orphans | write() and unlink() grant to expense_manager group |
| B6 | Inherit viewers | requester implies grant/project viewer roles |
| B7 | Archived categories | kept on existing drafts, cannot be newly selected |

## Tests Executed

- `test_expense_rules`: amount and date validation (2 tests)
- `test_expense_request`: field immutability, links, permissions (20 tests)
- `test_expense_funding_guards`: grant close, allocation cancel/return, period guards (6 tests)
- `test_expense_permissions`: record-level access, company isolation, multi-group users (11 tests)
- `test_expense_budget_neutrality`: create/edit/delete leaves figures unchanged (1 test)

Total: 40+ unit tests per ORM and TransactionCase model

## Deployment Notes

- Expense creation takes `ngo.funding.policy._lock()`, so concurrent funding edits retry once
- Forgotten drafts block grant close until deleted (noted for submission phase)
- Tests run only in disposable `ngo_test_*` databases

---

## devlog:generated

(To be filled by `make devlog`)

---

## Narrative

Implemented NGO-14 expense request addon per revision 5 design. The model enforces budget neutrality (no consumption or reservation), immutability of grant/project linkage, and positive amounts. Access control rules implement requesters-only visibility and manager override via ir.access.csv (Odoo 20 unified format, no separate ir.rule).

Four new funding guards block grant close, allocation cancel/return and identity/period edits while drafts exist. Guards use `sudo()` narrow reads to catch drafts the caller cannot see, ensuring integrity over visibility. Expense create shares NGO-11's row-lock protocol for concurrency safety; a parallel test suite races four scenarios.

Security tests verify direct reads, batch operations, multi-group and multi-company isolation against the real Odoo 20 engine. No budget-line consumption occurs during draft lifecycle; feature is budget-neutral per requirement.

Validation rules (domain/) reject bool, NaN, infinity, zero and negative amounts; date validation rejects incomplete periods and out-of-range dates. Category company must match grant; dates must fall in grant or allocation window.

---
