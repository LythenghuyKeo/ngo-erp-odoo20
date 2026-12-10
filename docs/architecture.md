# Architecture — NGO ERP on Odoo 20

**Status:** Starter baseline (MVP foundation), 2026-10-31  
**Technology:** Odoo 20 Community, PostgreSQL 16, Adminer, Docker Compose, GitHub Actions  
**Audience:** Junior developers, reviewers, project maintainers

## 1. Goal and scope

Develop an Odoo-based NGO ERP for grant and project oversight, expense approvals, procurement/financial tracking, and donor reporting. This repository implements **grant and NGO project registries with grant allocations**. The full MVP is a **planned backlog**, not implemented functionality.

### MVP capability roadmap

| Area | Phase 1 intent | Proposed addon | Starter status |
|---|---|---|---|
| Grants & Projects | Donors, grants, projects, budgets, funding | `ngo_grants`, `ngo_projects` | **Grant/project registries and allocations; project activation deferred** |
| Expense Requests & Approvals | Submit/validate/approve expenses, enforce budgets | `ngo_expenses` | Draft requests and submission validation; final approval/reservation deferred |
| Procurement & Finance | Vendors, POs, vendor bills, project expense links | `ngo_procurement` | Planned |
| Reporting | Budget vs actual, remaining funds, exports | `ngo_reporting` | Planned |

Odoo already includes Contacts and may provide reusable Purchase and Accounting features depending on edition, availability, and business configuration. **Evaluate existing Odoo modules before creating new models.** Do not duplicate standard procurement or finance concepts without justification.

## 2. Architecture decision: Clean Architecture adapted, not transplanted

The provided FastAPI example uses `src/core`, `src/usecase`, `src/web`, and `src/infrastructure`. Those are appropriate for a **custom standalone API**, but Odoo is a framework with integrated ORM, web UI, security, lifecycle, transactions, and module loading. A wholesale imitation (FastAPI routers, Pydantic DTOs, SQLAlchemy repositories, custom DI) would increase complexity and bypass native Odoo conventions.

**Adopt the Dependency Rule for business policy:** pure rules can be imported by outer layers, while pure rules never import Odoo or PostgreSQL. Use Odoo's native model, view, ACL, record-rule, module, and test mechanisms for framework concerns.

### Layer diagram

```text
┌───────────────────────────────────────────────────────────────┐
│ USER INTERFACE / FRAMEWORK                                   │
│ Odoo web client + XML views + controllers (only if needed)    │
├───────────────────────────────────────────────────────────────┤
│ APPLICATION ORCHESTRATION / ODOO ADAPTERS                    │
│ models/*.py, actions, ORM lifecycle, transactions, access    │
│ checks, workflow orchestration; services/ only when useful   │
├───────────────────────────────────────────────────────────────┤
│ DOMAIN RULES (INDEPENDENT, INNERMOST)                        │
│ domain/*.py: pure Python validation, classification, policy   │
│ No imports from odoo, XML, PostgreSQL, web frameworks        │
└───────────────────────────────────────────────────────────────┘
            Source-code dependencies point inward.

     models/grant.py  ───► domain/grant_rules.py
     views/*.xml      ───► Odoo model metadata
     Odoo ORM         ───► PostgreSQL
```

Odoo ORM and its models are **framework adapters**, not independent enterprise-domain entities. Avoid claiming the whole Odoo module is framework-agnostic; only extracted pure rules are.

### Module directory mapping

```text
addons/
└── ngo_grants/
    ├── __init__.py                 Odoo model package imports
    ├── __manifest__.py             Install dependencies + assets
    ├── domain/
    │   └── grant_rules.py          Pure policy / state transition rules
    ├── models/
    │   └── grant.py                fields, constraints, ORM actions
    ├── security/
    │   └── ir.model.access.csv     Odoo model ACL
    ├── views/
    │   └── grant_views.xml         Odoo list/form/action/menu
    └── tests/
        └── test_grant.py           Odoo TransactionCase tests
```

As features grow, add `services/` for real multi-model workflows, `wizards/` for temporary interactive operations, `reports/` for reporting, `controllers/` for **necessary** external HTTP endpoints, `data/` for configuration records, and `security/*.xml` for groups/record rules. **Do not create empty directories just to match a diagram.**

### Explicit dependency rules

| Component | May depend on | Must not depend on |
|---|---|---|
| `domain/` | Python standard library | Odoo ORM, PostgreSQL, web, services |
| `models/` | Odoo ORM, `domain/`, declared addon dependencies | Unrelated addon internals or direct SQL without justification |
| `services/` (future) | Odoo models/ORM, `domain/`, declared addons | Reverse dependency from `domain/` |
| `views/`, `security/` | Odoo model names, external IDs | Python business-policy implementation |
| `tests/` | Domain + Odoo test framework | Live production database |

**Cross-addon dependencies:** declare every addon dependency in `__manifest__.py`; integrate via documented models and services, avoid circular dependencies and hidden imports.

## 3. Runtime architecture

```text
              Local host (loopback only)
         ┌────────────────────────────────┐
Browser ─┤ localhost:8069 (Odoo Web UI)   │
         │ localhost:8080 (Adminer)       │
         └──────────────┬─────────────────┘
                        │ Docker network: backend
         ┌──────────────┴──────────────────┐
         │ odoo (official 20 base + addons)│
         │   Odoo core ORM / web server    │
         │   addon: ngo_grants             │
         └──────────────┬──────────────────┘
                        │ PostgreSQL TCP, db:5432
         ┌──────────────▼──────────────────┐
         │ postgres 16                    │
         │ Volume: postgres_data          │
         └─────────────────────────────────┘
          Odoo filestore: volume odoo_data

  Adminer ──(db:5432)──► PostgreSQL (developer inspection only)
```

- Dockerfile derives from dated `odoo:20.0-20261015` and copies custom addons into the image.
- Local `compose.override.yaml` bind-mounts addons, allowing edits while developing.
- CI calls `docker compose -f compose.yaml` **without** the local override; it tests packaged code in the immutable image.
- PostgreSQL health checks gate Odoo startup. Two named volumes keep database and Odoo filestore data when containers stop.
- Adminer uses a Compose profile and is not launched unless `--profile tools` is supplied.

## 4. Example use case: approve a grant

```text
Odoo UI: submitted grant form, Approve button (Grant Approver role)
    ↓
Odoo model adapter: ngo.grant.action_approve()
    ↓
Pure domain policy: next_grant_state('submitted', 'approve')
    ↓
Returns 'active' or raises ValueError
    ↓
Adapter translates exception to Odoo UserError
    ↓
ORM updates state in the current Odoo transaction
    ↓
Odoo framework persists transaction / renders the result
```

**Rule placement:**

- `domain/`: portable business invariants, policy decisions, state-transition rules.
- `models/`: field definitions, data persistence, Odoo ORM constraints, methods Odoo calls, access checks.
- `services/` (when justified): orchestration spanning multiple models, e.g. *verify budget → create request → reserve budget → submit approval*.
- `views/`: presentation and button wiring; not the sole source of a security or budget rule.

### Why no `ItemRepositoryPort`, DTOs, or custom migrations?

- Odoo models **already** abstract persistence and implement ORM transactions; avoid a redundant repository interface until a genuine boundary exists (e.g. external donor system).
- Odoo UI actions already bind to models; an internal Pydantic DTO layer adds duplication without benefit.
- Odoo module lifecycle manages module-defined ORM tables and changes. Do not introduce Alembic as a second migration controller for Odoo-managed models. Handle data changes through reviewed Odoo module upgrades or migration scripts.

## 5. Data, access, and safety

### Minimal example schema

```text
res.partner (existing Odoo model, extended by ngo_grants)
  id  ───────────────┐
  is_donor           │
  donor_type         │
  donor_status = active / inactive
                     │
ngo.grant            │
  id                 │
  name               │
  agreement_reference│
  funding_terms      │
  reporting_frequency│
  donor_id ──────────┘
  amount
  currency_id ─────────► res.currency
  start_date
  end_date
  state = draft / submitted / active / closed

ir.attachment
  res_model = ngo.grant
  res_id → ngo.grant.id
  raw (native binary storage)
```

Current validation: award amount must be finite and greater than zero, end date may not
precede start date, workflow transitions must be valid, and a newly assigned grant donor
must be an active, non-archived donor contact (`donor_id` is `ondelete="restrict"`).
Agreement reference and both dates are required on submission and approval. Direct
create/write cannot set an approval state. Incomplete drafts and legacy active/closed
records remain usable.
The existing amount/currency/date fields store the award terms; there are no duplicate
agreement amount/date fields or invented reporting defaults.

Supporting documents reuse `ir.attachment` linked directly to the grant. The document action
checks grant read access; native attachment parent-write checks authorize upload/change/delete.
An attachment read guard and download check require grant access even for legacy public/token
files. New sharing requests and empty uploads are rejected, and existing documents cannot be
detached from their original grant. Legacy scans can be replaced without editing their old
sharing metadata; those flags no longer bypass grant access. Direct storage-column writes
are rejected in favor of the native file replacement path, which maintains size/checksum.
The download hook's narrow `sudo()` reads only the resource model to choose
the authorization check; it never returns privileged file data. Other attachments retain
native behavior. No mail dependency or new document model is introduced.

The [NGO-10 lifecycle design](design/ngo-10-grant-approval.md) defines
Draft → Submitted → Active → Closed and Submitted → Draft on return. Submission
and approval require the NGO-09 agreement reference and dates. Each action stores
the latest actor/time; these fields are not a full event-history ledger. Draft,
Submitted and Closed are ineligible for future spending authorization. No expense
or allocation implementation exists in this addon.

### Security boundaries (must be expanded before real NGO usage)

- Grant Viewers can read; Grant Managers can create/read/write and submit/close.
  Grant Approvers inherit manager rights and alone can approve/return. No role can
  delete grants. Self-approval is allowed for a submitter holding the Approver role.
- State/audit writes are protected, and reviewed terms are frozen outside Draft for
  new grants. Explicitly marked legacy active/closed rows retain baseline editability.
  With `ngo_projects` installed, grants have company ownership and company-scoped
  access. Unassigned legacy grants remain readable under existing grant roles but
  cannot be allocated until explicitly assigned.
- The [NGO-07 contract](design/ngo-07-grant-project-contract.md) defines the proposed project/funding company boundary and approval gates. Its funding roles and company controls require implementation and tests before real use.
- Every new addon must define model access rights, validate authorization **server-side**, and test unauthorized actions.
- Financial reporting and procurement need currency, company, fiscal period, exchange rate, and reconciliation decisions. Define these before writing totals.
- Do not use `sudo()` to bypass access checks casually; log and review privileged changes.
- Do not bypass ORM with direct SQL unless you can justify correctness, concurrency, access rules, and migration behavior.
- Do not expose Adminer or the PostgreSQL port on the internet.

## 6. Delivery pipeline and environment strategy

```text
Developer branch
      │
      ▼
Pull Request
      │
      ├─ Ruff + Python compile
      ├─ Manifest / XML / CSV static checks
      ├─ Docker image build
      ├─ PostgreSQL 16 disposable DB
      └─ Install addon and run Odoo TransactionCase tests
      │
      ▼ (code review + green CI)
Merge to main
      │
      ▼
Build + publish custom image to GHCR
      │
      ▼
Manual promotion/deployment approval (NOT implemented)
```

**Deployment invariants:** image tag tied to a commit SHA; database and filestore backed up consistently; deploy in maintenance window where necessary; safe module upgrade; compatibility validation; documented rollback or restore. Treat database/filestore versions as coupled to the application release. CI is ephemeral and does not connect to production data.

### Required quality gates for future production delivery

1. Add build provenance, security scanning, image digest pinning, and dependency update policy.
2. Build a separate production Compose/Kubernetes environment with reverse proxy and HTTPS.
3. Use secrets management rather than long-lived passwords in development-style `.env`.
4. Restrict database listing, use hostname/database filters, and enforce production RBAC.
5. Implement reliable PostgreSQL + filestore backup, restoration drills, monitoring, and alerts.
6. Add staging to test module upgrade paths and migrations before production promotion.

## 7. Testing strategy

| Scope | Method | Example |
|---|---|---|
| Pure domain | Python unit tests or Odoo tests importing rules | amount/date and state transition |
| Odoo ORM | `TransactionCase` on disposable PostgreSQL | invalid amount raises `ValidationError` |
| Odoo UI | View registration and browser tests where useful | menu/action access and button behavior |
| Workflow | Integration tests using real addon dependencies | approval stages + budget reservation |
| Security | Access/record-rule tests | user cannot approve own request |
| Regression | CI run per PR + staging | behavior of existing Odoo model extensions |

**Do not rely on a green static lint pass to prove an Odoo addon installs.** The CI installation step is intentional. Always write tests for the rejected cases as well as success cases.

## 8. Design and code review principles

1. **Keep business rules centralized:** avoid duplicating grant validation between XML, model methods, and other addons.
2. **Use native Odoo APIs first:** `.create()`, `.write()`, `.search()`, `@api.constrains`, access rules, `ir.actions`, XML views.
3. **Small executable PRs:** one coherent outcome, tests, clear rollback, minimal unrelated changes.
4. **Do not change behavior accidentally:** identify affected workflows and preserve existing behavior unless the issue requires otherwise.
5. **Protect financial correctness:** budget allocations and approvals need atomic operations and concurrency tests.
6. **Declare dependencies:** avoid hidden cross-addon calls or duplicating core Odoo models.
7. **Review data models before implementation:** especially donor identity, multiple funding sources, currencies, project budgets, budget revisions, and approval authority.
8. **Auditability:** record who requested, approved, rejected, and modified financial actions.
9. **Readable before clever:** write a small service only when it removes actual domain duplication or clarifies orchestration.

## 9. Team ownership and milestones

Start with the starter installation and the grant module. Split the 4-person team by *bounded workflows* rather than unrelated files:

- **Developer A — Grants & Projects:** donor/grant/project definitions and budget allocation.
- **Developer B — Expenses & Approvals:** request and approval flow, reject/return logic, audit events.
- **Developer C — Procurement & Finance:** Odoo integration decisions, vendor/PO/bill links, financial correctness.
- **Developer D — Reporting & Platform:** budget vs actual, export, integration tests, documentation and CI maintenance.

Cross-review PRs across streams. Architecture and CI must not become one developer's bottleneck. Start with discovery spikes on built-in modules and shared data contracts **before** independent implementations diverge.

## 10. Deferred architecture decisions (record as ADRs)

- **ADR-001:** one NGO / multi-company / multi-tenant boundary?
- **ADR-002:** use built-in Accounting/Purchase vs implement limited alternatives in Community?
- **ADR-003:** donor, grant, program, project, budget hierarchy and currency conversions.
  Project/grant relationship: [NGO-03 design](design/ngo-03-project-grant-design.md) and
  [ADR-0003](adr/0003-project-grant-allocation.md), consolidated in the
  [NGO-07 contract](design/ngo-07-grant-project-contract.md) (MVP defaults
  reconfirmed by the requester; final team sign-off pending; programs and FX remain open).
- **ADR-004:** budget enforcement and concurrent expense approval reservation policy.
- **ADR-005:** external audit reports and Excel export format.
- **ADR-006:** production hosting, deployment, credential management, and recovery.

## References

- Odoo 20 [developer documentation](https://www.odoo.com/documentation/20.0/developer.html), [ORM](https://www.odoo.com/documentation/20.0/developer/reference/backend/orm.html), [testing](https://www.odoo.com/documentation/20.0/developer/reference/backend/testing.html), [module manifests](https://www.odoo.com/documentation/20.0/developer/reference/backend/module.html).
- Official [Odoo Docker image](https://hub.docker.com/_/odoo) and [image source](https://github.com/odoo/docker).
- Docker [Compose startup ordering and health checks](https://docs.docker.com/compose/how-tos/startup-order/).

## NGO-11 implementation boundary

The `ngo_projects` addon depends on native `project` and `ngo_grants`. It extends
`project.project` with an NGO flag, company-unique code, budget and restricted
funding totals while reusing native identity, dates, manager, company, currency
and archival. Ordinary projects keep native behavior. NGO records require explicit
NGO roles; no-group Odoo 20 access restrictions constrain native administrator,
employee and portal permissions. Task access also respects the parent NGO boundary.

`ngo.project.grant.allocation` is the only grant/project association, with a unique
pair, amount, eligibility window and controlled Draft/Approved/Cancelled states.
`ngo.project.grant.event` retains decision snapshots without publishing finance
values into native chatter or follower notifications. Parent limits and identity
changes are validated with the same grant → project → allocation locking/revision
protocol as decisions. Independent-transaction tests exercise sibling approvals
and concurrent budget reductions.

This is a requester-authorized phased amendment to NGO-07: full allocations are
included, historical grant companies remain unassigned until explicitly mapped,
and project activation is deferred. All NGO projects remain Draft; no spending
model or financial obligation reservation exists. Later obligation-bearing addons
must integrate amendment/cancellation guards before using these allocation limits.
See [NGO-11 design](design/ngo-11-project-registry.md) for roles, migration and
scope, and its [task record](tasks/2026-11-08-ngo-11-project-registry.md) for actual
verification results.


## NGO-17 budget authority

The NGO-13 baseline's `ngo.budget.line` remains in NGO Projects and references one
allocation and category, unique at database level. Categories also remain there for
baseline compatibility, differing from NGO-12's proposed ownership. Funding Approvers
authorize category budgets through server-side decisions; `ngo.budget.event` retains
immutable snapshots. Company and allocation-parent access boundaries apply to both.
Approved/Closed (including legacy-held) budgets consume allocation authority. Parent
withdrawals and reductions cannot invalidate these ceilings. Existing funding locks
serialize changes with parent mutations; category row locks protect selection against
archival. Displayed totals use normal access; private complete integrity reads never
return hidden records or sums. No accounting or reservation system is added.
See [NGO-17 design](design/ngo-17-grant-budget-allocation.md).


## NGO-18 expense submission boundary

`ngo_expenses` owns Draft to Submitted requests. Only the original requester with
requester rights can submit; the public action checks ORM access and validates the
whole batch before writing. Submitted requests are immutable. Grant/project funding
locks and category archival locks serialize eligibility checks with parent changes.
Existing draft funding blockers also cover submitted requests. Submission reserves
and consumes no funds; category budgets and project activation are not prerequisites.
Final approval and submitted return/cancellation remain deferred. See
[treatment and verification](tasks/2026-11-22-ngo-18-expense-submission.md).

## NGO-19 donor funding tracking boundary

`ngo_projects` owns donor funding tracking because grant company identity lives there.
`ngo.funding.schedule` records planned installments and `ngo.funding.receipt` records
actual receipts; the two are distinct so expected funding is never mistaken for cash.
Grant Managers record and reverse; grant viewers read company-scoped totals. Receipts
are immutable, idempotent on a case-folded bank/external reference (safe retries), and
corrected only by linked reversals. Recording needs a non-draft grant and raises no
spending authority — schedules and receipts stay decoupled from the allocation/budget
capacity protocol. See [design](design/ngo-19-donor-funding-receipts.md) and
[treatment and verification](tasks/2026-11-23-ngo-19-donor-funding-receipts.md).
