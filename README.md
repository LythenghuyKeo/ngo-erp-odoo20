# NGO ERP on Odoo 20

An NGO ERP starter built on Odoo 20 Community, PostgreSQL, Docker Compose and GitHub Actions.
It is not a full ERP yet. See [docs/architecture.md](docs/architecture.md) for the design and roadmap.

## Addons

| Addon | Purpose |
|---|---|
| `ngo_grants` | Donors and grants, with a Draft → Submitted → Active → Closed approval flow |
| `ngo_projects` | NGO project registry, grant-to-project funding allocations and [budget line approval](docs/design/ngo-21-budget-availability.md) and [budget adjustments](docs/design/ngo-29-grant-budget-adjustments.md) |
| `ngo_expenses` | Expense requests with Expense Manager and Grant Approver review |
| `ngo_procurement` | Links approved expense requests to existing RFQs; commitment posting remains deferred |
| `ngo_reporting` | Read-only grant budget overview by grant, project, category and currency |

Limits to know:

- Allocations are funding ceilings, not cash balances or spending authority.
- NGO projects stay in Draft. Project activation is not built yet.
- Budget availability is read-only. Final expense approval atomically reserves an approved
  project/category budget line, but does not authorize spending until procurement integration.
  Final approval requires a project. Currency conversion is still pending.
- The grant budget overview shows the current snapshot only; it does not reconstruct historical
  balances or combine totals across currencies.
- A linked purchase order confirms only while its reservation is active, in the same currency,
  and its total (with tax) does not exceed the reserved amount.

Details: [grant approval](docs/design/ngo-10-grant-approval.md),
[project registry](docs/design/ngo-11-project-registry.md),
[expense approval](docs/design/ngo-22-expense-approval.md),
[expense procurement link](docs/design/ngo-23-expense-procurement-link.md),
[grant budget overview](docs/design/ngo-24-grant-budget-overview.md).

## Requirements

- Docker Desktop, or Docker Engine with Compose V2
- Git and GNU Make
- About 8 GB of RAM and a few GB of disk

You do not need Python, PostgreSQL or Odoo on your machine.

## Setup

1. Clone the project.

   ```bash
   git clone https://github.com/LythenghuyKeo/ngo-erp-odoo20.git
   cd ngo-erp-odoo20
   ```

2. Create `.env`, then set `POSTGRES_PASSWORD` and `ODOO_MASTER_PASSWORD` to two different
   strong passwords. Never commit `.env`.

   ```bash
   make setup
   ```

3. Start Odoo, PostgreSQL and Adminer.

   ```bash
   make up
   ```

4. Open http://localhost:8069/web/database/manager. Enter the master password and create a
   database named `ngo_dev`. Use an admin password that differs from the master password.

5. In Odoo, turn on Developer Mode, open **Apps**, update the app list and install
   **NGO Grants**. Install **NGO Projects** the same way if you need it.

Adminer runs at http://localhost:8080. Log in with system PostgreSQL, server `db` (not
`localhost`), and the user and password from `.env`.

Odoo and Adminer listen on `127.0.0.1` only. PostgreSQL is not exposed to your host.

## Commands

Run `make help` for the full list.

```bash
make up            # Build and start everything
make ps            # Show container status
make logs          # Follow Odoo logs
make restart       # Apply Python-only changes
make upgrade       # Upgrade NGO addons in ngo_dev
make test          # Fresh install and tests in ngo_test
make test-update   # Upgrade and tests in an existing ngo_test
make quality       # Lint, format check, repo checks, link check
make down          # Stop containers, keep data
```

Set `DB` or `TEST_DB` to use another database. Run tests only in a disposable database, never
in `ngo_dev`. After changing models, XML, security files or the manifest, run `make upgrade`.

`make quality` needs Ruff 0.13.0 (the version CI uses): `python3 -m pip install ruff==0.13.0`.


## Repository layout

```text
addons/              Odoo addons (domain/, models/, security/, views/, tests/)
docker/              Container entrypoint
docs/architecture.md Architecture and roadmap
docs/design/         Feature designs and contracts
docs/adr/            Decision records
scripts/             Repository and review checks (scripts/ci/ holds CI-only checks)
.claude/skills/      Project agent skills (odoo-issue-prep, odoo-code-review)
.github/workflows/   CI and image publishing
```

## CI

Every pull request runs lint, format and repository checks, builds the image, installs the
addons in a disposable database, runs the Odoo tests, rehearses an upgrade, and checks funding
races. After a merge to `main`, CI publishes the image to GitHub Container Registry.

CI does not deploy. Deployment, database upgrades on live data and backups are manual. A green
build is not permission to change a live database.

## Troubleshooting

| Problem | Fix |
|---|---|
| Docker daemon error | Start Docker Desktop |
| Port 8069 or 8080 is in use | Change the host port in `.env`, then run `make up` |
| Odoo cannot reach the database | Run `docker compose logs db odoo` and check `.env` |
| Addon not in Apps | Update the app list and check `__manifest__.py` |
| Python change not visible | Run `make restart`. For schema changes, run `make upgrade` |
| Database login fails after changing the password | The volume keeps the old role password. Use `ALTER ROLE`, or start a fresh disposable volume |

## Data safety

Odoo files live in `odoo_data` and records in `postgres_data`. Back up both together. Do not
edit Odoo tables in Adminer.

```bash
docker compose --profile tools down      # Safe: removes containers only
docker compose --profile tools down -v   # Dangerous: also deletes all local data
```

## More

- [Agent and contributor rules](AGENTS.md)
- [Odoo 20 developer documentation](https://www.odoo.com/documentation/20.0/developer.html)
