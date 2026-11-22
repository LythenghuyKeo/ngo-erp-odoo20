# NGO ERP — Odoo 20 Starter

A **junior-friendly starter repository** for an NGO ERP on **Odoo 20 Community**, **PostgreSQL**, **Adminer**, **Docker Compose**, and **GitHub Actions**. The repository includes `ngo_grants` and `ngo_projects` for grants, an NGO project registry and grant allocations; it is **not** the full NGO ERP MVP.

> Start here. For decisions, module boundaries, data flow, Clean Architecture mapping, security, and the feature roadmap, see [architecture.md](docs/architecture.md).

## 1. What you will run

| Service | Image | Local address | Notes |
|---|---|---|---|
| Odoo | Custom image **based on** `odoo:20.0-20261015` | http://localhost:8069 | Built from `Dockerfile` |
| PostgreSQL | `postgres:16.15-bookworm` | Docker network only (`db:5432`) | Named volume preserves data |
| Adminer | `adminer:5.5.1` | http://localhost:8080 | Optional developer tool |

Only Odoo and Adminer are published, and only to **127.0.0.1**. PostgreSQL is not exposed to your host by default.

### Requirements

- Docker Desktop (macOS/Windows) or Docker Engine + Compose V2 (Linux).
- Git, Make (GNU Make), and a code editor.
- Recommended: 8 GB RAM or more and several GB of available disk space.
- An internet connection for the first image pull.
- No local Python, PostgreSQL, or Odoo installation is required.

Confirm the commands work:

```bash
docker --version
docker compose version
git --version
```

## 2. First-time setup (junior checklist)

### Step 1 — clone the project

```bash
git clone --branch main https://github.com/LythenghuyKeo/ngo-erp-odoo20.git
cd ngo-erp-odoo20
```

If you received a ZIP, extract it and open the project folder instead.

### Step 2 — create local credentials

```bash
make setup
```

Open `.env` and **change the two password placeholders**. The PostgreSQL password and the Odoo master password must be different. Use random, strong passwords; do not commit `.env`.

- `POSTGRES_USER`: PostgreSQL role (default `odoo`)
- `POSTGRES_PASSWORD`: PostgreSQL role password
- `ODOO_MASTER_PASSWORD`: Odoo database-manager/master password (**not** your user login password)
- `ODOO_DB_NAME`: Suggested Odoo database name (default `ngo_dev`; create this name in Step 5)
- `ODOO_HTTP_PORT`, `ADMINER_HTTP_PORT`: Host ports, if you need to change them

### Step 3 — start all three services

```bash
make up
```

Explanation:

- `--build` builds the application image from the official Odoo 20 base and copies project addons.
- `--profile tools` starts Adminer along with Odoo and PostgreSQL.
- `-d` runs services in the background.
- `compose.override.yaml` is automatically loaded **only for normal local Compose commands**; it mounts `./addons` into Odoo for editing.

Check:

```bash
make ps
make logs
```

The database health check must pass before Odoo starts. The first run can take longer because images must be downloaded.

### Step 4 — open Odoo and Adminer

- **Odoo:** http://localhost:8069
- **Adminer:** http://localhost:8080

Adminer login:

| Field | Value |
|---|---|
| System | PostgreSQL |
| Server | `db` (not `localhost`) |
| Username | `POSTGRES_USER` from `.env` |
| Password | `POSTGRES_PASSWORD` from `.env` |
| Database | `postgres` initially, or `ngo_dev` after creating the Odoo database |

Within Docker, `db` is the PostgreSQL hostname. `localhost` in the Adminer container points to Adminer itself, **not** PostgreSQL.

### Step 5 — create the Odoo development database

Open http://localhost:8069/web/database/manager (or follow Odoo's initial setup screen):

1. Enter the **Odoo master password** from `.env`.
2. Choose database name **`ngo_dev`** (matching `ODOO_DB_NAME` in `.env`).
3. Set an administrator email and a **different** user-login password.
4. Choose your desired language/country and create the database.
5. Log into Odoo.

> Keep master, database, and admin-user passwords distinct. Creation is a manual one-time setup on local machines; CI creates a disposable test database automatically.

### Step 6 — install the sample NGO module

In Odoo, enable Developer Mode (Settings / Activate Developer Mode). Go to **Apps**, update the apps list if prompted, clear the default Apps filter if necessary, search for **NGO Grants**, and install it.

Once installed, the **NGO ERP → Donors** and **NGO ERP → Grants** menus should appear. Give your user the **Grant Manager** role and Contacts **Creation** right, create an active donor under **Donors** (the grant form's Donor field can also create one), then create a test grant for that donor. Enter a positive Award Amount, Agreement Reference and Agreement Start/End Dates before submission. Use **Submit for Approval**, then have a user with the separate **Grant Approver** role select **Approve**. The grant becomes Active and a Grant Manager can close it. Only active, non-archived donors can be newly assigned to grants.

The grant form also records Funding Terms and Reporting Frequency. Blank reporting frequency
means it has not been recorded; **No Scheduled Reports** is an explicit agreement term. Use
**Documents** to upload supporting files after saving a grant. Grant Viewers can read/download
files; Grant Managers can upload, replace and remove them. Grant documents remain private,
including legacy files previously marked public or token-shared. Incomplete drafts remain
editable, and existing active/closed grants do not need agreement details backfilled on update.

New grants follow **Draft → Submitted → Active → Closed**. Approvers can return submitted
records to Draft for amendments; reviewed terms are frozen outside Draft. Grant Approvers
inherit manager rights, but managers do not automatically gain approval authority. Self-approval
is allowed when the submitter also has the Approver role. Direct state/audit writes are blocked.
The Approval Audit section records the latest submit, approval, return and closure actor/time.
On upgrade, pre-workflow active/closed records are marked **Legacy Approval** without invented
historical approval details and keep their existing editability. Copies start in Draft with
cleared audit fields. See [NGO-10 design](docs/design/ngo-10-grant-approval.md) for the matrix,
migration and limitations. Installing the optional NGO Projects addon adds company controls; expenditure enforcement remains future work.

If the module is absent, check `docker compose logs odoo`, refresh the Apps list, and verify the addon path. The example module lives at `addons/ngo_grants`.

### NGO Projects and grant allocations

Install **NGO Projects** from Apps to add the registry and grant associations; this
installs native Odoo Project as a dependency. Give users **NGO Project Viewer**,
**NGO Project Manager**, or **Funding Approver** as appropriate. Viewers can read
company-scoped NGO records. Managers maintain their assigned projects and prepare
allocations; Funding Approvers approve, return or cancel allocations. The funding
role does not grant project editing or grant approval, and no users get it automatically.
Self-approval requires the preparer to hold both manager and funding roles.

Create an NGO project with an explicit company and a code, unique within that
company after trimming/uppercasing (including archived projects). Enter a manager,
project dates and budget before preparing funding. Existing ordinary projects stay
ordinary. Historical grants keep unassigned ownership until a Grant Manager selects
the correct company; new grants receive their selected/current company. Unassigned
legacy grants cannot be linked. Grant, project, donor, dates and allocation currency
must be compatible; allocations use the common company currency.

Use **Grant Allocations** to associate a grant/project pair and enter an amount and
inclusive eligibility window. Approval requires an Active grant, an unarchived NGO
project and available award/project capacity. Returns and cancellations require a
reason and preserve every prior decision. Only never-decided Draft allocations may
be deleted. Archive projects to preserve codes, associations, approvals and totals.
Copies/templates require a new code and never carry allocations.

**Project activation remains deferred** in this phase: NGO projects stay Draft even
when funding is approved. Allocations represent funding ceilings, not cash balances
or spending authority. Expense approvals, commitments and FX remain outside this phase; category budget
approval is described in the NGO-17 section below. See the [NGO-11 phased design](docs/design/ngo-11-project-registry.md).

## 3. Daily development commands

Run `make help` to see the available shortcuts. Common commands:

```bash
make setup                 # Create .env once; edit its passwords before starting
make up                    # Build and start Odoo, PostgreSQL, and Adminer
make start                 # Start Odoo and PostgreSQL without Adminer
make tools                 # Add Adminer to the running services
make ps                    # Inspect container status
make logs                  # Follow Odoo logs
make restart               # Restart Odoo after Python-only changes
make upgrade               # Safely upgrade installed NGO addons in ngo_dev
make test                  # Install and test both NGO addons in ngo_test
make test-update           # Upgrade both NGO addons and rerun tests in ngo_test
make down                  # Stop containers and preserve data volumes
```

Set `DB` or `TEST_DB` to use different databases, for example `make upgrade DB=ngo_dev` or `make test TEST_DB=ngo_test`. `make down` keeps the PostgreSQL and Odoo data volumes. To remove those volumes, use the documented Docker command with `-v` only when you intend to delete the local data.

### Python linting and formatting

Ruff is used for both linting and formatting; Black is not required. Install Ruff 0.13.0 to match CI, then run:

```bash
python3 -m pip install ruff==0.13.0
make lint                 # Check Python lint rules
make format               # Format Python source
make format-check         # Check formatting without changing files
make validate             # Validate manifests, XML, CSV, and Python syntax
make quality              # Run lint, format check, and repository validation
```

CI enforces Ruff linting and formatting on pull requests and pushes to `main`. For changes to Python models, XML, security, or the manifest, run `make upgrade`; it stops Odoo while applying the upgrade and restarts the service afterward, even if the upgrade command fails.

### Local automated Odoo tests

**Use a disposable test database, not `ngo_dev`.** Stop the running Odoo server only if necessary to free resources; test DB uses the same PostgreSQL server but a different database.

```bash
docker compose run --rm odoo \
  odoo -d ngo_test -i ngo_grants,ngo_projects \
  --test-tags /ngo_grants,/ngo_projects --stop-after-init --without-demo
```

For subsequent test runs against existing `ngo_test`, use `-u ngo_grants,ngo_projects` instead of `-i ngo_grants,ngo_projects`. To get a clean installation test, drop only `ngo_test` first (through Adminer or PostgreSQL), **never** the development database.

Static checks (if Python 3 is installed on your host):

```bash
python3 scripts/validate_repo.py
python3 -m compileall -q addons scripts
```

## 4. Repository layout

```text
odoo20-ngo-starter/
├── .github/workflows/ci-cd.yml    # PR CI, main-branch container publish
├── .env.example                   # Local environment template (no real secrets)
├── .gitignore
├── .dockerignore
├── Dockerfile                     # Custom application image FROM official Odoo 20
├── Makefile                       # Shortcuts for Docker, tests, and quality checks
├── compose.yaml                   # Reproducible base stack (no dev bind mounts)
├── compose.override.yaml          # Local development addon bind mount
├── docker/start-odoo.sh           # Secure runtime Odoo config generation
├── addons/
│   └── ngo_grants/                # Example installable Odoo addon
│       ├── __init__.py
│       ├── __manifest__.py
│       ├── domain/grant_rules.py   # Pure, framework-independent business rules
│       ├── models/grant.py        # Odoo ORM model and adapters
│       ├── security/ir.access.csv
│       ├── views/grant_views.xml
│       └── tests/test_grant.py
├── scripts/validate_repo.py       # Manifest, XML, CSV sanity checks
├── ruff.toml
└── docs/
    ├── architecture.md            # Architecture and engineering decisions
    └── JUNIOR_TASKS.md            # Task split, acceptance criteria, PR checklist
```

## 5. CI/CD (GitHub Actions)

Workflow: `.github/workflows/ci-cd.yml`

**Every pull request:**

1. Install Python 3.12 and Ruff; lint and compile source.
2. Validate manifests, referenced XML, and access CSV files.
3. Build the real Odoo 20 application image.
4. Start PostgreSQL with Compose and wait for its health check.
5. Install both NGO addons in a disposable database and run their Odoo tests.
6. Inspect the pinned runtime source, rehearse installation on existing grants/projects,
   upgrade both addons, and verify independent-transaction funding races.
7. Remove temporary containers and volumes.

**After a successful push to `main`:** build and publish the custom Odoo image to **GitHub Container Registry** using the repository's `GITHUB_TOKEN`, tagged `:main` and `:<commit SHA>`.

> **CD scope:** This starter **publishes** a tested image; it does **not** automatically deploy to a production server. Real deployment needs an approved target environment, image promotion policy, safe module upgrades, backups, HTTPS, secrets, and rollback plan. Do not treat a green workflow as permission to alter a live NGO database.

### Set up GitHub

1. Push this folder to a new GitHub repository.
2. Check **Actions** is enabled; verify **Packages** permissions allow writing packages with `GITHUB_TOKEN`.
3. Open a PR; make sure `validate-and-test` passes.
4. Merge to `main`; the `publish-image` job should create `ghcr.io/<owner>/<repo>:main`.
5. Require CI checks and code review in GitHub branch-protection settings.

If the repository or package has restrictive organization permissions, adjust the organization's allowed `GITHUB_TOKEN` package settings. Do **not** add a personal access token just to make the starter workflow work.

### What is *not* automated

- Production deployment or database migration.
- Odoo module upgrade on an existing persistent database.
- Backup/restore or disaster recovery.
- Production security audit, performance testing, and the remaining ERP workflows.

## 6. Troubleshooting

| Problem | Check / fix |
|---|---|
| Docker daemon error | Start Docker Desktop; `docker info` |
| Port 8069 or 8080 in use | Change `.env` host port, then `docker compose --profile tools up -d` |
| Odoo cannot connect to DB | `docker compose logs db odoo`; review `.env` and database health |
| Adminer connection refused | Use server **`db`**, PostgreSQL user/password from `.env` |
| Addon missing | Apps → Update Apps List; check addon bind mount and `__manifest__.py` |
| Python model changes not visible | Restart Odoo; for ORM schema changes, upgrade module |
| `-u ngo_grants` fails | Read full Odoo error; check XML/CSV and database state; do not delete volumes |
| Forgot Odoo master password | Update `.env` and restart Odoo; master password is distinct from Odoo user password |
| DB password changed but login still fails | Postgres volume keeps original role credentials; changing `.env` alone does **not** change existing DB roles. Use `ALTER ROLE` or initialize a fresh **disposable** volume |

### Data safety

```bash
# SAFE: stop and remove containers only
docker compose --profile tools down

# DANGEROUS: also deletes postgres_data + odoo_data named volumes
# docker compose --profile tools down -v
```

Odoo attachments and filestore live in `odoo_data`, while relational data lives in `postgres_data`. **Back up both together.** Do not use Adminer to modify Odoo-managed tables directly; use the ORM or proper module upgrades.

## 7. Documentation and team workflow

- [Agent instructions and test naming conventions](AGENTS.md) ([Claude entry point](CLAUDE.md))
- [Architecture and Clean Architecture adaptation](docs/architecture.md)
- [NGO-03 project, grant, and budget design proposal](docs/design/ngo-03-project-grant-design.md)
- [Official Odoo 20 developer documentation](https://www.odoo.com/documentation/20.0/developer.html)
- [Official Odoo Docker image](https://hub.docker.com/_/odoo)
- [Official Docker Compose documentation](https://docs.docker.com/compose/)

**Definition of done for a junior developer:** setup reproducible on a clean machine, testable business rule, access control considered, reviewable PR, updated documentation, and green CI.


## NGO-17 category budget approval

On the NGO-13 baseline, NGO Projects owns categories and budget lines. Assigned NGO
Project Managers prepare Draft lines under Grant Allocations; Funding Approvers
approve them individually or in an atomic batch. Budget Lines provides Approve,
Return to Draft, Cancel, Close, Reopen and Review Legacy Authority actions.
Every action except ordinary approval requires a decision reason. Previously
approved drafts can be amended only by Funding Approvers. Self-approval needs both
preparation and funding roles. Grant-only roles do not authorize budget operations.

Approved and Closed lines count against allocation capacity; Close freezes rather
than releases the ceiling. Return or Cancel releases category authority. Allocation
withdrawal is blocked until its authorized category budgets are withdrawn. Allocation
forms show Budgeted Amount and Unbudgeted Amount separately from grant authority.
These figures do not represent expenditure availability or cash.

Legacy Approved/Closed lines retain their amounts and states with Needs Review set.
They count conservatively but are not verified spending authority. A Funding Approver
must review them with a reason or withdraw them to Draft for correction. Archived
categories retain history; fresh approval requires an active category. Existing
expense requests remain budget-neutral. See the
[NGO-17 design](docs/design/ngo-17-grant-budget-allocation.md) for migration and recovery.

## NGO-18 expense submission

Expense Requesters can submit their own Draft requests with **Submit**. Submission
rechecks the active grant, active category, company, positive amount and eligible
dates. Project-linked requests additionally require an unarchived NGO project and
an approved grant allocation. Project activation and approved category budgets are
not required. Grant-only requests remain supported.

Submitted requests are frozen and cannot be deleted or resubmitted. Managers may
prepare another requester's draft but cannot submit it on their behalf. Existing
funding safeguards continue for submitted requests. Submission creates no approval,
reservation, budget consumption or accounting entry. Final approval remains deferred.
Submitted requests currently have no return/cancel action; resolving their funding
blockers requires the future approval/resolution workflow. Review drafts carefully
before submitting them.
