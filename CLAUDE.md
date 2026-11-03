# NGO ERP: Odoo 20 addon development guide

@AGENTS.md

This guide covers the whole repository and imports shared test naming rules.
Read README.md and architecture.md, then inspect the active checkout before editing.

## Repository and runtime

- Build NGO ERP features on Odoo 20 Community and PostgreSQL 16 using Docker
  Compose. Dockerfile pins the Odoo image; do not change that pin incidentally.
- Custom addons live in `addons/`; the starter grant registry is `ngo_grants`.
  Inspect which additional addons actually exist in the checked-out branch.
- Treat architecture roadmaps, design proposals and open PRs as plans until the
  relevant code is present. Do not assume a proposed model or security role exists.
- Reuse Odoo Contacts, Project, analytic accounts, Purchase and Accounting where
  appropriate. Verify Community availability before depending on a feature.
- The running container's Odoo source is the reference for the pinned build.
  Consult official Odoo documentation when needed; do not assume older Odoo
  examples or a moving upstream branch match the installed version.

## Start each task

1. Inspect Git status, applicable guidance, manifests, related models, views,
   security and tests. Read the issue's acceptance criteria and scope.
2. Preserve unrelated changes. Use a clean branch/worktree when work is already
   in progress; do not reset, overwrite, or stash another task's files silently.
3. Identify existing Odoo models and addon dependencies before adding new ones.
4. Turn each behavior, authorization rule and data invariant into a concrete
   implementation and verification step. Follow accepted design decisions.
5. For investigation-only tasks, deliver the design and decision record without
   implementing database models. Implement when the task authorizes that scope.

## Architecture and addon layout

- `domain/`: pure Python business policies. Import the standard library only;
  do not depend on Odoo, SQL, HTTP, views or outer adapters.
- `models/`: ORM fields, persistence, workflow actions, authorization and adapters
  that translate domain errors into appropriate Odoo errors.
- `views/`: XML presentation and actions. `security/`: roles and access domains.
- Add `wizards/`, `controllers/`, `reports/`, `data/` or `services/` only for an
  actual feature. Do not create empty layers to resemble another framework.
- Do not add FastAPI routers, SQLAlchemy repositories, Alembic or duplicate DTO
  layers around Odoo-managed persistence without a separately justified boundary.
- Extend an existing model with `_inherit` and no new `_name` when retaining its
  identity. Use a new `_name` only for a genuinely new persistent concept.
- Use `TransientModel` for temporary wizards; keep financial history persistent.
- Each addon needs `__manifest__.py`, root/package imports and declared runtime
  dependencies. Avoid circular dependencies and undeclared cross-addon imports.
- Declare every installed XML/CSV/data file in the manifest. Load groups before
  their access entries and referenced views/actions in a valid dependency order.
- Keep external IDs stable and namespaced. Make seed/configuration data and
  upgrade operations safe to rerun. Add directories and assets only as needed.

## Python and ORM conventions

- Follow existing snake_case names, Odoo field suffixes such as `_id`/`_ids`,
  and action methods named `action_<verb>`. Use Ruff and the repository config;
  CI pins Ruff 0.13.0, Python checks target 3.12, and line length is 100.
- Use explicit package re-exports, for example `from . import grant as grant`,
  consistent with this repository's linted `__init__.py` files.
- Use the Odoo ORM for normal reads and writes. Keep multi-record methods safe;
  use `ensure_one()` only for operations that genuinely require one record.
- Preserve `super()` behavior and return values. Use `@api.model_create_multi`
  for create overrides and handle every values dictionary in a batch.
- Define compute dependencies completely. Choose stored versus computed fields
  deliberately, and review `compute_sudo` and user/company context dependencies
  whenever a computed value includes permission-sensitive information.
- Use `Many2one`, `One2many` and `Many2many` according to the business cardinality.
  Use an explicit association model when the relationship has amounts, dates,
  approval states or other attributes. Do not maintain competing editable links.
- Enforce required fields and invariants on the server. UI required flags,
  domains, readonly attributes and onchange handlers are usability aids.
- Constraints must account for create/write defaults, imports, direct ORM calls,
  parent edits and relevant child changes. Use database constraints for atomic
  uniqueness/checks where suitable; the pinned build supports `models.Constraint`.
- Use `ValidationError` for invalid data, `UserError` for invalid user operations
  and `AccessError` for denied permissions. Preserve actionable error messages.
- Keep transaction ownership with Odoo. Do not commit inside normal model
  methods. Use savepoints where appropriate and reviewed lifecycle/upgrade hooks
  for schema or data transitions.
- Raw SQL requires a specific reason such as migration or locking, parameterized
  values, ORM flushing/cache handling, access review and meaningful tests.

## Odoo 20 compatibility

- Inspect installed core examples before choosing an API or field name. For
  example, this build uses `ir.access` with operation strings and access domains;
  do not paste older `ir.model.access` permission-column examples unchanged.
- The repository's access CSV header is
  `id,name,model_id,group_id/id,operation,domain`. Follow its model-name format
  and verify entries by installing the addon, not just parsing the CSV.
- The pinned configuration API uses typed methods such as
  `ir.config_parameter.get_str()` and `set_str()`; verify any other API you use.
- Use current `<list>` views and targeted inherited-view XPath expressions.
  Preserve standard form behavior and test views through module installation.
- Reuse existing Odoo field names instead of creating semantic duplicates.
  For example, Project uses `date_start` and `date` for its start/end dates.

## Authorization and sensitive data

- Define explicit roles and least-privilege access for every new model. Group
  permissions grant operations; company/record domains restrict their scope.
- Protect public workflow actions as well as create/write/unlink. Hiding a button
  does not secure an RPC call, import, direct state write or forged context default.
- Keep approval metadata server-managed and validate allowed state transitions.
  Do not use a client-supplied context flag as an authorization bypass.
- Apply field-level restrictions to sensitive amounts and derived totals, not
  only to underlying records. Portal users must not gain internal funding data.
- Use company consistency checks and access domains together. Test enabled-company
  boundaries, cross-company relationships and ordinary users without feature roles.
- Use `sudo()` only in a narrow, justified internal operation. Do not return
  hidden records or privileged aggregate values through broadly readable fields.
- Preserve standard functionality for records outside an addon's feature scope,
  including creation, editing, copying, archiving and existing access behavior.

## NGO financial and data rules

- Use `Monetary` fields with explicit currencies and currency precision helpers.
  Reject invalid/nonfinite amounts. Never sum or silently convert mixed currencies.
- Keep planned budgets, approved funding, commitments, expenses, cash receipts and
  actual accounting balances distinct. Do not label a funding ceiling as cash.
- Protect aggregate limits against concurrent transactions. A constraint that
  searches and sums child records alone does not prevent simultaneous overspend.
- Lock affected records in a consistent order and account for repeatable-read
  snapshots and whole-transaction retries. Test concurrent approvals and reductions.
- Revalidate dependent allocations when parent amounts, dates or ownership change.
  Keep approval history and archived records in the appropriate historical totals.
- Decide deletion, archiving, copying, template and amendment policies explicitly.
  Do not copy financial commitments or erase approved history accidentally.
- Existing records need a reviewed ownership/backfill mapping when adding required
  company fields. Do not infer historical ownership from the person upgrading.
- Test fresh installation and upgrade with existing data for schema changes.
  Document migrations, compatibility limits and rollback/restore requirements.

## Views and external endpoints

- Keep presentation in XML views and business/security rules in server code.
  Declare views, menus, actions and any assets in the addon manifest.
- Verify referenced external IDs, field visibility, related-field behavior and
  inherited views against the installed version. Do not edit Odoo core files.
- Add controllers only for required interfaces; define authentication, authorization,
  validation and applicable request protections explicitly.
- Integration-test new endpoints, including unauthorized and invalid requests.
  Do not expose secrets, stack traces or internal donor/funding information.

## Tests and quality gates

- Follow AGENTS.md for separate test filename and function/method naming rules.
  Import Odoo test modules in `tests/__init__.py`; do not assume pytest discovery.
- Unit-test pure domain policies. Use Odoo `TransactionCase` for ORM, workflow and
  permission behavior, with post-install tags where dependencies require them.
- Test successful behavior, rejected cases, role/company boundaries, direct-write
  bypasses and regressions. Use realistic users, not only superuser fixtures.
- Test financial races with independent real transactions. Odoo test wrappers or
  runner mutexes must not accidentally serialize the scenario being tested.
- Run `make quality` for application changes. It runs Ruff lint/format checks,
  the repository validator and Python compilation; it does not prove installability.
- Inspect Makefile and CI on the active branch: test addon lists may differ.
  Run Docker install/update tests for every changed addon and relevant dependency.

## Docker commands and data safety

```bash
make setup                  # Creates .env only if missing; configure locally
make compose-check          # Requires configured local credentials
make quality
make test TEST_DB=ngo_test
make test-update TEST_DB=ngo_test
```

- Never print or commit `.env` credentials. Keep database, master and login
  passwords separate. Do not overwrite another checkout's local configuration.
- Use disposable test databases, not `ngo_dev`. Inspect existing containers first.
  Isolate parallel investigations with a distinct Compose project, volumes,
  image tag and any published ports; do not replace a shared development image.
- Normal local Compose loads the read-only addon bind mount from
  `compose.override.yaml`. CI explicitly uses `-f compose.yaml` to test baked code.
- For packaged-addon verification, build the image and test without development
  source mounts. A passing bind-mounted run does not prove the package is correct.
- Python-only edits may need restart; model/XML/security/manifest changes need a
  module upgrade. Initial installation uses `-i`; updating installed addons uses `-u`.
- Do not restart/upgrade an existing persistent database without task authorization.
  Back up database and filestore together before authorized persistent migrations.
- `make down` preserves named volumes. Volume deletion is only for explicitly
  disposable resources; scope cleanup to the exact project created for the task.

## Documentation, Git and completion

- Keep commits focused, preserve unrelated work, and use the requested branch
  name or repository branch convention. Explain any stacked PR dependency.
- Update relevant user/developer docs and add an implementation record under
  `docs/tasks/YYYY-MM-DD-short-task-name.md` for implemented features.
- Record actual behavior, examples, authorization flow, checks run and limitations.
  Label proposed work as proposed; do not present examples as installed features.
- Run `git diff --check` and review the final diff. Do not run application tests
  merely for prose-only edits; validate documentation links/imports instead.
- In PRs, lead with the problem and resulting behavior, then validation and any
  migration/dependency requirements. Report unavailable checks honestly.
- Do not merge or deploy without task authorization; publishing an image is not deployment.
