# NGO-10: Grant approval lifecycle

Issue: https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/15

## Scope and acceptance

Implement the requester-approved lifecycle and legacy handling described in
`docs/design/ngo-10-grant-approval.md`, building on merged NGO-06 and NGO-09.
Valid actions succeed, unauthorized/invalid actions and direct-write bypasses fail,
audit fields reflect the actual actor/time, and old grants keep their identities.

## Assignment and progress

| Task | Owner | Files / acceptance | Status |
|---|---|---|---|
| Inspect prerequisites and approve policy | Codex | Current main, requester decisions | Complete |
| Review design | Review agent | `docs/design/ngo-10-grant-approval.md` | Complete; safeguards incorporated |
| Implement lifecycle | Codex | domain, model, security, views, manifest, migration | Implemented |
| Verify migration, transitions and permissions | Codex | tests and upgrade harness | Fresh Odoo CI passed; actual upgrade/concurrency pending |
| Documentation and final security/code review | Codex + review agent | All changed files | Complete; merge bypass fixed and verified |

## Environment

Local Git/CLI authentication cannot fetch the private repository. Main was read
through the connected GitHub tool into an isolated snapshot in /private/tmp;
the original checkout and its uncommitted NGO-06 changes are untouched. The
snapshot tree was verified against GitHub's main tree. The exact signed main commit
was restored from its GitHub payload/signature and its SHA verified before using it
as the local shallow baseline.
Docker daemon is unavailable and the Docker desktop application was not found.
Local runtime source verification and Odoo checks remain blocked. The remote baseline is
main at 6b87daa8432f72598c40e78d76d02b2657b92f95 (merged NGO-09, PR #58).

## Implementation

- `addons/ngo_grants/domain/grant_rules.py`: four allowed transitions; every other
  state/action pair raises ValueError.
- `addons/ngo_grants/models/grant.py`: server role checks, protected state/audit
  creation and writes, context-default sanitization, latest-operation actors/times,
  reviewed-term freeze, batch prevalidation and compatibility approval alias.
- `addons/ngo_grants/security/grant_security.xml`: Grant Approver implies Manager;
  no user is automatically assigned the role. Existing access CSV is sufficient.
- `addons/ngo_grants/views/grant_views.xml`: submit/approve/return buttons, term
  read-only expressions, approval audit/provenance and submitted status.
- `addons/ngo_grants/__manifest__.py`: version 20.0.1.3.0.
- `addons/ngo_grants/migrations/20.0.1.3.0/post-migrate.py`: ORM-only backfill of
  legacy provenance for active/closed rows without approval evidence. Does not
  change business data or invent approvals; genuine new approvals are excluded.
- `addons/ngo_grants/tests/test_grant_lifecycle.py`: matrix, real-role success and
  denial, context/direct-write bypasses, copies, term freeze, batches, agreement
  checks, migration repeatability and genuine-approval exclusion.
- `addons/ngo_grants/tests/__init__.py`: registers the new tests.
- `addons/ngo_grants/tests/test_grant.py`,
  `addons/ngo_grants/tests/test_grant_permissions.py`,
  `addons/ngo_grants/tests/test_grant_agreement.py`, and
  `addons/ngo_grants/tests/test_donor.py`: adapt existing workflow fixtures to
  explicit submission/approval; retain ordinary Manager and Viewer tests.
- `scripts/check_grant_approval_upgrade.py`: baseline NGO-09 seed and NGO-10 verify
  harness, restricted to disposable ngo_test_* databases; preserves document bytes
  and grant data and verifies legacy usability and permission guards.
- `scripts/check_grant_agreement_upgrade.py`: incomplete legacy draft check now
  uses submission, the new agreement-validation entry point.
- `README.md`, `docs/architecture.md`, `docs/README.md` and
  `docs/design/ngo-10-grant-approval.md`: document behavior and explicit limitations.

## Security/data and rollback

No new model, raw SQL, context authorization bypass or production upgrade.
`addons/ngo_grants/models/res_partner_merge.py` adds a narrowly scoped sudo read
solely to enforce the shared reviewed-term invariant before native FK reassignment;
no privileged records/totals are returned. This also protects historical references
when a contact no longer has its donor flag.
Application methods do not commit. Only the disposable upgrade seed harness commits
fixtures. Approver inherits manager rights, including document management; assigning
Manager alone does not authorize decisions. Self-approval is explicitly allowed.
Legacy term-editability is intentional; new approved terms remain frozen. Audit
fields retain only the latest operation, not a complete event history. No company
mapping/isolation or expense approvals are implemented.

Before a separately authorized persistent upgrade, back up database and filestore
together. Restore the matching pair with old code to roll back; a code revert alone
cannot handle submitted rows safely. Do not drop databases or delete history.

## Checks and remaining validation

Executed from the isolated snapshot:

- `make lint format-check validate RUFF=/private/tmp/ngo10-tools/bin/ruff` — passed
  using Ruff 0.13.0; manifests/XML/test registration and compileall passed.
- `git diff --check` — passed.
- Standalone Python import of the actual domain module, enumerating the same matrix
  as test_transitions_when_all_state_action_pairs_checked_match_matrix — passed all
  30 pairs (4 accepted, 26 rejected). This is domain verification, not an Odoo run.
- `make test TEST_DB=ngo_test_ngo10_fresh COMPOSE='docker compose --project-name ngo10-test --env-file /Users/bp-keo/Downloads/odoo20-ngo-starter/.env'`
  — blocked before installation: cannot connect to Docker daemon.
- `make test-update TEST_DB=ngo_test_ngo10_fresh COMPOSE='docker compose --project-name ngo10-test --env-file /Users/bp-keo/Downloads/odoo20-ngo-starter/.env'`
  — blocked before upgrade for the same reason.
- Baseline seed → actual upgrade → verify rehearsal: not run; Docker unavailable.
- Running-container Odoo source verification and concurrency integration testing:
  not run; Docker unavailable. No runtime/concurrency safety claim is made.

The local standalone matrix check used this reproducible command:

```bash
python3 - <<'PYCODE'
import importlib.util
spec = importlib.util.spec_from_file_location("rules", "addons/ngo_grants/domain/grant_rules.py")
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)
expected = {("draft", "submit"): "submitted", ("submitted", "approve"): "active",
            ("submitted", "return"): "draft", ("active", "close"): "closed"}
for state in ("draft", "submitted", "active", "closed", "unknown"):
    for action in ("submit", "approve", "return", "close", "activate", "unknown"):
        if (state, action) in expected:
            assert rules.next_grant_state(state, action) == expected[state, action]
        else:
            try:
                rules.next_grant_state(state, action)
            except ValueError:
                pass
            else:
                raise AssertionError((state, action))
print("PASS: 30 transition pairs; 4 allowed, 26 rejected")
PYCODE
```

## Final review

The independent code/security review identified one bypass: native contact merge
can reassign grant donors without grant.write. Fixed by applying the shared
reviewed-term guard before the merge. Added real-user regressions for submitted,
active, closed, donor-flag-cleared, legacy and unchanged destination cases in
`addons/ngo_grants/tests/test_donor.py`. The reviewer verified the focused fix and found no further actionable findings.
Fresh-install runtime tests subsequently passed in GitHub CI. Actual upgrade
rehearsal and concurrency remain pending; the PR stays a draft review candidate.

- `make devlog DATE=2026-11-08` — generated/refreshed the daily facts block.
- `make quality RUFF=/private/tmp/ngo10-tools/bin/ruff` — passed after the reviewed
  merge fix, including `make docs-check` (15 code files, 2 task/daily records).
- Final `git diff --check` — passed. Independent design, final code/security review
  and focused fix verification completed; no remaining actionable review findings.

## GitHub CI evidence

[Draft PR #59](https://github.com/LythenghuyKeo/ngo-erp-odoo20/pull/59) runs
against the updated main baseline. [CI run](https://github.com/LythenghuyKeo/ngo-erp-odoo20/actions/runs/42452427618)
passed docs/static checks, built the actual Odoo image and ran:

```bash
docker compose -f compose.yaml run --rm -T odoo \
  odoo -d ngo_ci -i ngo_grants --test-tags /ngo_grants \
  --stop-after-init --without-demo
```

The final Odoo test result was **0 failed, 0 errors out of 83 tests**. Logs confirm
the lifecycle, legacy migration-function and donor-merge regressions executed.
This verifies fresh installation and the ORM tests. It does not prove actual
baseline schema upgrade/migration discovery or concurrency; those remain pending,
as does direct inspection of the running container source. No image was published
or deployment performed by this pull-request run.
