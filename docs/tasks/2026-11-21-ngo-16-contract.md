# NGO-16 contract implementation

Scope: Issue #21, standalone contract, fictional source-linked worksheet, Decimal validator and
regressions. No database or accounting integration or dashboard/export. Publication was initially
withheld; the requester subsequently explicitly authorized commit, push and PR creation.

## Tasks and files

- [x] Confirm financial policies with the requester, including nonrecoverable tax eligibility.
- [x] Draft `docs/design/ngo-16-financial-reporting-contract.md` with source/dependency boundaries.
- [x] Implement `scripts/verify_ngo16_reconciliation.py` and independent expected totals in
  `docs/examples/ngo-16-reconciliation.csv`.
- [x] Add `scripts/tests/test_ngo16_reconciliation.py` for financial cases, malformed input,
  duplicate sources, company/currency, approvals and current-state cutoff boundaries.
- [x] Add focused `Makefile` and `.github/workflows/ci-cd.yml` checks and documentation index links.
- [x] Execute relevant checks, refresh daily log and review every changed file independently.

## Policy authorization

Requester approved same-company currency only, current-state cutoff only, eligible posted vendor
cost plus explicitly attributed nonrecoverable expense-account tax, recoverable VAT/manual
journals/stock/FX excluded, matching commitment tax basis, final closure stable after credits,
separate cash Paid/Received without cash cap, full Actual and negative Available on overbilling,
and explicit approval evidence with Funding Approver budget/release authority. Closed approved
grants remain included; unverified legacy awards do not qualify.

## Verification and limits

Prior audit evidence remains a dated baseline, not results for the new implementation. The
historical audit record now points to this later work without changing its original findings.
`README.md`, `docs/README.md` and `docs/architecture.md` describe the new standalone checks
and preserve the distinction from operational reporting.

| Executed command | Actual result |
|---|---|
| `python3 scripts/verify_ngo16_reconciliation.py` | Exit 0; 42 fictional records, two grants and four budget expectations reconcile |
| `python3 -m unittest discover -s scripts/tests -p 'test_ngo16_reconciliation.py' -v` | Initial 29 tests passed; strengthened classification made 30 pass; final suite currently 37 tests passed |
| Regression reproduction before two review fixes | New ancestry test raised KeyError; new approval chronology test failed because no exception was raised (32 tests, one failure and one error) |
| Same suite after fixes | All 32 tests passed; five additional financial/relationship regressions brought the final passing count to 37 |
| `make reconciliation-check` | Exit 0; sample and all 37 tests pass, including 15 expected-measure tampering subcases and CLI failure checks |
| `/private/tmp/ngo-ci-tools/bin/ruff check addons scripts` | Exit 0 |
| `/private/tmp/ngo-ci-tools/bin/ruff format --check addons scripts` | Exit 0 |
| `python3 -m compileall -q addons scripts` | Exit 0 |
| `make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff` in original directory | Exit 2; pre-existing ignored cache-only NGO Expenses directory has no manifest; lint/format pass |

The validator uses no ORM, SQL, sudo, network or business-record writes. No Odoo addon/model,
schema, security rule, accounting transaction or migration changed. Accordingly no restart,
module upgrade or new database test is required for this standalone change. Earlier baseline
Odoo tests are not credited as NGO-16 integration tests. Full image/stack CI is not rerun locally;
the new regression command is wired into CI. Publication and the resulting PR checks were
subsequently authorized by the requester.

Real extraction, approval authenticity, tax/account configuration, cash matching/completeness,
Odoo non-admin authorization and historical snapshots remain explicit integration dependencies,
not silent zeroes or claims of completion. The expected fictional totals were reviewed
independently.

## Final verification and review

All 12 changed/new files were copied, preserving their repository paths, into the existing
clean detached checkout at /private/tmp/ngo16-audit-baseline. It has the same baseline HEAD
and only the two tracked NGO addon directories, without the unrelated ignored cache-only
directories in the original working folder.

- `make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff` in that checkout: exit 0; lint,
  formatting, manifests/test registration, compilation, sample reconciliation, 37 regressions
  and documentation checks passed.
- `make devlog` and `make docs-check` in the original directory: exit 0; four code files and
  three task/daily documents checked. The design and sample are also inspected by final review.
- `git diff --check`: exit 0. Explicit no-index checks also inspect new untracked files because
  ordinary Git diff does not include them; no whitespace diagnostics remain.
- A review-focused agent read every changed/new file, independently recalculated the sample,
  reran `make reconciliation-check` (all 37 passed), and completed the security/regression
  review. Both actionable findings were fixed and verified; no findings remain.

The standalone NGO-16 artifacts are implemented and locally verified. This is not a claim
that the operational accounting/reporting dependencies are implemented. At the end of local
implementation HEAD was unchanged and all changes were uncommitted. The requester then
authorized publication; `make reconciliation-check` was rerun successfully before commit.
No migration, merge or deployment is authorized by that publication request.
