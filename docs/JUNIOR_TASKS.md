# Junior Developer Tasks & PR Checklist

## Sprint 0 — Every developer can run the stack

**Task SETUP-01 — Reproduce setup on a new machine**

- [ ] Clone/download repository and change `.env` passwords.
- [ ] Run `docker compose --profile tools up -d --build`.
- [ ] Confirm all three containers; visit Odoo on `localhost:8069` and Adminer on `localhost:8080`.
- [ ] Create local database `ngo_dev`; install NGO Grants.
- [ ] Create a sample donor and grant; activate/close a grant.
- [ ] Run tests against `ngo_test`, *not* `ngo_dev`.
- [ ] Report any undocumented setup blockers in a small PR.

**Task SETUP-02 — Prove CI works**

- [ ] Open a PR; verify `validate-and-test` passes.
- [ ] Intentionally create a failure in a temporary branch (e.g. syntax error) and confirm CI reports red.
- [ ] Restore the clean code, rerun, and confirm green.
- [ ] After review, merge to `main` and verify GHCR package was published.

## Sprint 1 — Learn Odoo by extending one feature at a time

**Task NGO-01 — Grant form enhancement:** add a grant reference code with tests, validate behavior on repeated creation, document migration implications.

**Task NGO-02 — Security baseline:** implement explicit grant viewer/manager groups and access tests; remove broad internal-user CRUD once roles are agreed.

**Task NGO-03 — Projects model design:** write a 1-page domain model and review donor–grant–project relationships before implementation.

**Task NGO-04 — Budget rules discovery:** identify a budget-availability invariant and concurrency scenarios, create tests for insufficient and simultaneous requests.

> Prefer a small pull request with a single demonstrated result over a single large PR combining all MVP modules.

## Standard PR template

```text
## Problem
What business or engineering issue does this solve?

## Scope
What files/modules change? What is deliberately out of scope?

## Approach
Why this Odoo-native design? Where are pure business rules?

## Security / data
ACLs, record rules, auditability, currency, transactions, migrations?

## Tests
Commands run and results, including rejected/edge cases.

## Risks and rollback
Effect on existing databases, module upgrade and recovery.

## Reviewer notes
What decisions or edge cases deserve extra attention?
```

## Reviewer checklist

- [ ] Requirements and accepted state transitions are clear.
- [ ] Manifest dependencies, XML views, and security CSV are correct.
- [ ] No unnecessary duplicate Odoo ORM repository or SQLAlchemy setup.
- [ ] Business rule is not enforced in the UI alone.
- [ ] Tests cover success, invalid inputs, unauthorized access, and meaningful edge cases.
- [ ] Module installation and upgrade behavior considered.
- [ ] No committed credentials or destructive database operations.
- [ ] Changes are scoped, named, and documented; CI green.
