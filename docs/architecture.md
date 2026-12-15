# Architecture

Stack: Odoo 20 Community, PostgreSQL 16, Adminer, Docker Compose, GitHub Actions.

## 1. Scope and roadmap

The goal is an NGO ERP for grant and project oversight, expense approval, procurement and
finance tracking, and donor reporting. Not all of it is built.

| Area | Addon | Status |
|---|---|---|
| Grants | `ngo_grants` | Donors, grants, approval workflow, documents |
| Projects | `ngo_projects` | Project registry, grant allocations, [budget line approval](design/ngo-21-budget-availability.md) and [budget adjustments](design/ngo-29-grant-budget-adjustments.md). Project activation is deferred |
| Expenses | `ngo_expenses` | Expense requests with multi-level approval and atomic budget reservations; a linked purchase order may be confirmed within its reservation |
| Procurement | `ngo_procurement` | Links approved expenses to RFQs; confirmation requires an active reservation covering the order total ([NGO-26](design/ngo-26-po-confirmation-reservation.md)), and commitments are created for confirmed orders without double counting the reservation ([NGO-27](design/ngo-27-po-commitment-tracking.md), proposed) |
| Reporting | `ngo_reporting` | Read-only current-snapshot grant budget overview using the NGO-21 service. No historical balances, cross-currency totals or export. See the [NGO-24 design](design/ngo-24-grant-budget-overview.md), [contract](design/ngo-16-financial-reporting-contract.md) and [event prototype](design/ngo-20-budget-vs-actual-prototype.md) |

Check existing Odoo modules (Contacts, Purchase, Accounting) before creating a model. Do not
copy standard procurement or finance concepts without a reason.

## 2. Layers

We use Clean Architecture only where it fits Odoo. Odoo already provides the ORM, UI, security,
transactions and module loading. Do not add FastAPI routers, DTOs, SQLAlchemy repositories or a
second migration tool.

Keep business rules in plain Python and let Odoo handle everything else:

```text
views/*.xml, controllers/    Odoo UI (controllers only if needed)
        ↓
models/*.py                  ORM, workflow actions, access checks, error translation
        ↓
domain/*.py                  Pure rules. No odoo imports
```

Dependencies point down. The Odoo model layer is a framework adapter, so only the code in
`domain/` is framework-independent.

| Folder | May use | Must not use |
|---|---|---|
| `domain/` | Python standard library | Odoo, PostgreSQL, web code |
| `models/` | Odoo ORM, `domain/`, declared addon dependencies | Other addons' internals; raw SQL without a reason |
| `views/`, `security/` | Model names, external IDs | Business rules written in Python |
| `tests/` | `domain/`, Odoo test framework | A production database |

Declare every addon dependency in `__manifest__.py`. Avoid circular dependencies and hidden imports.

Add `services/`, `wizards/`, `reports/`, `controllers/` or `data/` only when a feature needs
them. Do not create empty folders.

**Where a rule goes**

- `domain/`: invariants, policies and state transitions.
- `models/`: fields, persistence, constraints, actions and access checks.
- `services/`: workflows across several models, only when justified.
- `views/`: presentation only. A view is never the only place a security or budget rule lives.

**Example: approving a grant.** The Approve button calls `ngo.grant.action_approve()`. The model
checks the user's role, asks `next_grant_state('submitted', 'approve')` in `domain/` for the next
state (or an error), turns an error into a `UserError`, and the ORM saves the new state in the
current transaction.

## 3. Runtime

```text
Browser ── localhost:8069 ──► Odoo (official 20 image + addons) ──► PostgreSQL 16 (db:5432)
Browser ── localhost:8080 ──► Adminer ───────────────────────────► PostgreSQL
Volumes: postgres_data (database), odoo_data (filestore)
```

- The `Dockerfile` builds on a dated `odoo:20.0-20261015` image and copies the addons in.
- `compose.override.yaml` mounts `./addons` for local editing. CI uses `compose.yaml` alone and
  tests the packaged image.
- A PostgreSQL health check must pass before Odoo starts.
- Adminer starts only with `--profile tools`. Odoo and Adminer bind to `127.0.0.1`. Never expose
  Adminer or the PostgreSQL port to the internet.

## 4. Security

- Every addon defines model access rights and checks authorization on the server. Tests must
  cover rejected actions.
- Grants: Viewers read. Managers create, edit, submit and close. Approvers inherit manager rights
  and alone approve or return. Nobody can delete a grant. A submitter who is also an Approver may
  approve their own grant.
- Grant state and audit fields cannot be written directly. Reviewed terms are frozen outside Draft.
  Legacy active and closed grants keep their old editability.
- With `ngo_projects`, grants belong to a company and access is company-scoped. Legacy grants
  without a company can be read but not allocated until a company is set.
- Grant documents reuse `ir.attachment` and require access to the parent grant, including legacy
  public or shared files. The download hook uses `sudo()` only to read the parent model name.
- Reporting and procurement need decisions on currency, company, fiscal period, exchange rate
  and reconciliation before any total is written.
- Use `sudo()` and raw SQL only with a reason, and review them.

Related designs: [grant approval](design/ngo-10-grant-approval.md),
[project registry](design/ngo-11-project-registry.md),
[expense approval](design/ngo-22-expense-approval.md),
[expense procurement link](design/ngo-23-expense-procurement-link.md),
[grant and project contract](design/ngo-07-grant-project-contract.md).

## 5. Delivery

```text
Pull request → Ruff, compile, manifest/XML/CSV checks → image build → disposable PostgreSQL
→ addon install and Odoo tests → review → merge to main → publish image to GHCR
```

Deployment is manual and not built. Before production, plan for:

1. Image digest pinning, security scanning and a dependency update policy.
2. A production stack with a reverse proxy and HTTPS.
3. A secrets manager instead of a development `.env`.
4. Database list restrictions and production access control.
5. Tested backup and restore for PostgreSQL and the filestore, plus monitoring.
6. A staging environment to test upgrades before production.

The image tag must match a commit SHA. The database and filestore must be backed up together and
restored with compatible code.

## 6. Testing

| Scope | Method |
|---|---|
| Domain rules | Plain Python tests |
| ORM and workflows | `TransactionCase` on a disposable database |
| Security | Access and record-rule tests as non-admin users |
| UI | View and browser tests where useful |

A green lint run does not prove an addon installs, so CI installs it. Test rejected cases as well
as successful ones.

## 7. Design principles

1. Keep each business rule in one place, not repeated in XML and models.
2. Use native Odoo APIs first.
3. Keep pull requests small, with tests and a rollback plan.
4. Do not change existing behavior by accident.
5. Budget allocation and approval must be atomic and tested for concurrency.
   Procurement and commitment races are covered in
   [NGO-28](design/ngo-28-financial-concurrency-tests.md) (proposed).
6. Record who requested, approved, rejected and changed each financial action.
7. Review data models before building, especially donor identity, currencies, budgets and
   approval authority.
8. Prefer readable code. Add a service only when it removes real duplication.

## 8. Open decisions

Record each as an ADR when decided.

- Single NGO, multi-company or multi-tenant boundary.
- Built-in Accounting and Purchase, or limited alternatives in Community.
- Donor, grant, program, project and budget hierarchy, and currency conversion. See
  [NGO-03 design](design/ngo-03-project-grant-design.md),
  [ADR-0003](adr/0003-project-grant-allocation.md) and the
  [NGO-07 contract](design/ngo-07-grant-project-contract.md). Team sign-off is pending, and
  programs and currency conversion are open.
- Budget enforcement and concurrent expense approval.
- Audit reports and Excel export format.
- Production hosting, deployment, credentials and recovery.

## References

- [Odoo 20 developer documentation](https://www.odoo.com/documentation/20.0/developer.html)
- [Odoo Docker image](https://hub.docker.com/_/odoo)
- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
