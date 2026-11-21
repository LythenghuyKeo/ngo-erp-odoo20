# NGO-16 independent engineering verification

Historical audit of the pre-implementation branch. Subsequent requester-authorized work is
recorded in `docs/tasks/2026-11-21-ngo-16-contract.md`; the original score and missing-file
observations below are not a reassessment of those later artifacts.

**Date:** 2026-11-21 (Asia/Phnom_Penh)
**Target:** feat/ngo-16-financial-reporting-contract at 8a02844acc72af2a64177ddca3e26cfd18df8ed2
**Issue:** [NGO-16 / #21](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/21)
**Verdict:** BLOCKED — required artifacts and financial policy decisions are missing.
**Artifact score:** 0/30; unassessable criteria earn no points. This is not a measured failure rate or a score of the existing grant/project application.

## Scope, assignments and completed audit work

The requester confirmed that this branch is the intended target and asked to document missing evidence. The main agent inspected requirements, source, runtime metadata and verification results. A separate review-focused agent independently checked financial/security findings and reviews the final changed files. No implementation, commit, push, PR, merge or deployment is authorized by this audit.

- [x] Verify branch, tracked tree and required artifact existence before execution.
- [x] Read Issue #21 and dependency issues/specifications; distinguish merged documentation from implementation.
- [x] Inspect current grant/project authorization, relationships, approvals and history.
- [x] Inspect native source in the running Odoo 20 container.
- [x] Execute independent baseline checks and disposable-database tests.
- [x] Recalculate the existing NGO-04 example with Decimal, separately from missing NGO-16 evidence.
- [x] Record financial counterexamples, unresolved decisions and unavailable tests.
- [ ] Verify NGO-16 worksheet, validator, regressions and acceptance criteria: blocked by their absence.

## 1. Target and evidence boundary

The initial tracked working tree was clean. HEAD, local main and origin/main all resolved to the target SHA above; there were zero commits ahead of origin/main and no tracked diff. The branch name alone is not implementation evidence. The tracked addon tree contains only NGO Grants and NGO Projects.

The following required paths were checked using shell file-existence checks before any attempt to execute the validator:

| Required artifact | Result |
|---|---|
| docs/examples/ngo-16-reconciliation.csv | Absent; shell existence check exit 1 |
| scripts/verify_ngo16_reconciliation.py | Absent; shell existence check exit 1 |
| NGO-16 design/data-contract document | No match in tracked docs or scripts |
| NGO-16 automated tests | No match in tracked addons or scripts |
| NGO-16 PR | None in the repository's returned PR inventory |

The missing validator was **not executed**. No replacement worksheet or validator was invented to obtain passing evidence. Issue #21 is open, all scope/acceptance items are unchecked, and its comments were empty at inspection.

GitHub connector access returned 404; authenticated local `gh` reads succeeded. One supplementary all-ref history search failed with an unreadable tree object, so this report makes no assertion that these files never existed in repository history. Their absence from the audited HEAD and working tree is independently established.

### Dependency status at inspection

| Dependency | Specification | Actual implementation status |
|---|---|---|
| NGO-04 / Issue #4 | `docs/design/ngo-04-grant-budget-reporting.md`; documentation PR #54 merged, issue closed | Requirements only. Proposed accounting, reporting and reservation code is absent from this branch. Section 13 still labels defaults recommendations, not accepted decisions. |
| NGO-12 / Issue #17 | `docs/design/ngo-12-budget-category-contract.md`; documentation PR #61 merged, issue closed | Approved for implementation with business sign-off pending. No category model on audited HEAD. Category/budget code exists on open, unmerged PR #62. |
| NGO-15 / Issue #20 | Design exists on open PR #64, inspected at bca396023b105564c160c7029cc9f2d4c18ab850 | Not on audited HEAD. Its commitment foundation does not implement automatic PO/bill attribution, releases or reporting. The issue explicitly scopes out procurement implementation. |
| NGO-13 / #62 and NGO-14 / #63 | Open PRs targeting main | Budget/category and draft expense code are unmerged; do not treat their field names or green checks as an approved NGO-16 data source. |

Unmerged NGO-15 references below are observations of that exact PR commit, not claims about files present here.

## 2. Findings, highest severity first

### F1 — P1: NGO-16 acceptance evidence is absent

Issue #21 requires source/formula documentation, filters, currency/cutoff policy and a reconciled worksheet. None is delivered on the audit target. Consequently financial correctness, validator rejection behavior and reporting authorization cannot be accepted. Evidence: the artifact inventory in section 1 and unchanged HEAD. Missing files have no source lines to cite.

**Disposition:** document the blocker; do not create a new financial contract during an independent verification task.

### F2 — P1: Upstream commitment formula can release obligations for draft bills

`docs/design/ngo-04-grant-budget-reporting.md` lines 151–156 uses native quantity invoiced to reduce open commitment, while Actual includes posted journal items only. In the running pinned source, purchase/models/purchase_order_line.py lines 261–272 includes invoice lines whenever move state is not cancel; draft vendor bills therefore contribute to quantity invoiced.

A synthetic execution of that exact native method returned quantities draft=4, posted=4, cancel=0. Decimal counterexample: approved obligation 1,000 for 10 units, draft bill for 4 units, posted Actual 0. The proposed formula reports open commitment 600 and prematurely frees 400 of budget. This is a confirmed specification/runtime mismatch, **not an executed NGO-16 reporting defect**. Posted-only financial recognition must not reuse native quantity invoiced without a reviewed eligibility calculation.

**Disposition:** block copying the upstream formula into NGO-16. Resolve the authoritative posted-attribution/quantity policy in the contract before implementation. No dependency branch or accounting source was changed.

### F3 — P1: Financial authority and policy are not resolved

Current source has no approved-budget, actual, cash, receipt or commitment ledger. In open PR #64, commitment amount fields are scalar Monetary fields without calculation/posting hooks (addons/ngo_procurement/models/commitment.py lines 49–68); its tests explicitly expect no commitment after PO approval. The unmerged budget state field is writable and has no approval action/audit workflow in addons/ngo_projects/models/budget.py lines 166–170 and 238–244. A field whose value says approved is not independent proof of approval authority.

NGO-12 names NGO Grants as the category owner (lines 7–8), whereas the unmerged implementation places it in NGO Projects. NGO-15's ownership table also places allocations/budgets in NGO Grants although actual allocations belong to NGO Projects. These mappings must be reconciled against the branch selected for implementation.

Tax/eligible account treatment, FX conversion/corrections, payment and receipt attribution, cash caps, budget amendments, historical reporting and release authority remain gates in NGO-04 section 13 and unmerged NGO-15 section 15. Do not silently select their proposed defaults.

Release/credit example using the proposed NGO-15 formula: C=100, posted B=60, release R=40 gives open=0; credit=20 changes B to 40 and open to 20. This does not prove the release itself was undone: the 20 might represent a previously billed obligation reopening. It does expose an unresolved distinction between a partial amount release and terminal obligation closure. The policy must say whether this credit reopens payable obligations and how authorized final releases survive refunds; section 4's release-stability statement alone does not settle that choice.

### F4 — P1: Historical balances and reporting cutoffs are unsupported

NGO-04 lines 264–279 explicitly labels commitments/availability as at run date, not past period end, because current quantities cannot reconstruct history. Its after-period-end Actual column avoids mixing live commitments with period-end Actual, but it is still a proposed live report. No NGO-16 policy reconciles that limitation with historical reruns.

Current grant audit fields hold latest transitions and explicitly mark unknown legacy approval provenance (`addons/ngo_grants/models/grant.py` lines 83–95, 143–145). Allocation events retain decision amount/currency/window, but grant/project/company fields are live related references (`addons/ngo_projects/models/allocation_event.py` lines 16–28, 42–54). No complete report snapshot, effective-dated budget history or accounting attribution history exists. Neither current status nor current labels establish what was approved or posted at a historical cutoff.

### F5 — P2: Existing remaining fields are not available spending budget

`addons/ngo_projects/models/grant.py` lines 34–40 computes award minus currently approved allocations. `addons/ngo_projects/models/project.py` lines 54–59 computes project budget minus currently approved allocations. These are unallocated funding ceilings. Relabeling either as Available Budget would ignore commitments and posted costs and confuse allocation capacity with expenditure capacity.

### F6 — P2: Reporting permissions and attribution remain unverified

Current grant/project/allocation/event boundaries exist in `addons/ngo_projects/security/ir.access.csv` lines 2–22; allocation relationships enforce common company/currency and eligibility dates in `addons/ngo_projects/models/allocation.py` lines 150–182. Event mutation is prohibited by public ORM methods. The baseline tests exercise real non-admin users, cross-company denial and direct state/audit bypass attempts.

These controls do not verify an absent reporting query. There is no category attribution on posted accounting lines, grant-specific payment reconciliation, donor receipt link, or report aggregation boundary on this branch. In unmerged NGO-15, same-company commitment reads are granted to internal users, while existing funding totals require NGO Project Viewer. A future aggregate must explicitly reconcile those access policies and preserve source record rules; no privileged reporting aggregation was authorized or tested here.

### F7 — P2: Local checks encounter ignored cache-only addon directories

The user's working directory has ignored NGO Expenses/Procurement directories containing only bytecode caches from other branches. `scripts/validate_repo.py` lines 36–42 treats every directory under addons as an addon and fails on the missing expense manifest. Thus `make quality` in the original directory exits 2 after lint/format pass. The exact tracked HEAD passes the same command in a clean detached audit checkout. Cache directories were preserved; this environmental/pre-existing validator behavior is outside NGO-16's scope and is not a financial implementation defect.

## 3. Financial source and formula verification matrix

This is an audit of available evidence, not approval of a new contract. Unknowns remain blockers.

| Measure | Authoritative evidence on audited HEAD | Eligibility, company/currency and cutoff conclusion |
|---|---|---|
| Approved award | ngo.grant.amount and currency_id; workflow active/closed plus approved_on or legacy_approval | Modern approval is server checked; legacy approval date/actor may be unknown. Company belongs to the grant through NGO Projects and may be unassigned for legacy records. Inclusion of closed/legacy awards and historical revisions needs an explicit cutoff policy. |
| Approved allocation | Allocation amount, state, parent grant/project, related company/currency and decision events | Current approved rows are identifiable; approval requires active grant and unarchived project. Common company currency enforced. Event time differs from eligibility window. Historic selection/revisions require explicit policy; do not add award and allocation as independent income. |
| Approved budget | No model on HEAD | Project ngo_budget_amount is a project ceiling, not an approved category budget. Unmerged budget state is not sufficient approval provenance. No approved-budget cutoff can be verified. |
| Open commitment | No model/integration on HEAD | Native PO line is only a candidate source. No traceable approved release ledger, posted bill attribution, tax/FX basis or historical cutoff. Upstream quantity and amount formulas are not interchangeable; see F2/F3. |
| Actual expenditure | No account integration, eligible-account map or funding attribution | Native posted journal items are candidate evidence, not all posted balances or bill totals. Require reviewed expense eligibility, unique attribution, signed credits/reversals, source IDs, company and approved currency policy. Accounting date and posting-as-known cutoff must be distinguished. Exclude draft/cancelled moves and payment/receipt lines. |
| Paid amount | No grant/budget attribution of accounting reconciliations | Native payment state/amount alone cannot allocate partial settlement, credits, multiple bills or noncash reconciliation to a grant. Need approved reconciliation/cash and cutoff definitions. Never add payments to Actual. |
| Received amount | No grant link on donor cash transactions | Same donor may fund multiple grants. Need explicit grant allocation and approved inbound/refund/reversal policy. Keep receipts separate from expenditure and category availability; do not duplicate a grant receipt per category/project. |
| Available budget | No implemented source/calculation | Approved budget minus eligible Actual minus eligible open commitment is a proposed basis, conditional on common company/currency, tax, release, overspend and cutoff policies. No zero substitution for unavailable sources; no cash cap or FX policy inferred. |

Native runtime inspected: Odoo 20.0-20261015, source revision 49529f034a60e4e9838e08e0a5616e5f2f38c601; container Python 3.12.3; PostgreSQL 16.15. Host checks use Python 3.12.12 and Ruff 0.13.0.

Relevant native paths under /usr/lib/python3/dist-packages/odoo/addons: account/models/account_move.py lines 132–165 (accounting date, state and move type), 653 (reversal); account/models/account_move_line.py lines 78–79 (parent state/accounting date), 136–175 (company-currency balance versus transaction-currency amount); account/models/account_payment.py lines 37–53 (states) and 121–129 (amount/direction); account/models/account_partial_reconcile.py lines 17–20, 50–66 (matched lines, company-currency amount, max date); purchase/models/account_invoice.py line 662 (purchase_line_id). Native purchase states are draft/sent/to approve/purchase/cancel, without a done state in this pinned version.

Runtime metadata in the new audit database confirms grant, allocation and allocation-event models present; category, budget, expense, commitment, bill-attribution, account.move and account.payment models absent. Shipped native source availability is not the same as an installed dependency or implemented NGO attribution.

## 4. Reconciliation and negative-test coverage

| Requested verification | NGO-16 result |
|---|---|
| Normal financial scenarios and every expected total | Blocked: worksheet and expected values absent |
| Incorrect expected totals genuinely fail | Blocked: validator absent; no negative test executed |
| Missing/invalid fields, empty input, duplicates | Blocked: no schema or executable validator |
| Negative amounts, zero/boundary conditions | Blocked: no signed amount/credit/release policy or validator |
| Currency mismatches and unsupported aggregation | Blocked: no NGO-16 currency grouping/conversion rules or validator |
| Credit notes, reversals, cancellation, partial billing and overbilling | Blocked: no source-attribution fixtures/integration; no accounting records modified to manufacture evidence |
| Partial payments and donor receipt attribution | Blocked: no matching/attribution contract or tests |
| Reporting cutoffs and reproducible history | Blocked: no approved as-of policy or historical data fixtures |

No NGO-16 regression test was added: there is no implementation or approved input contract to exercise. Tests that invent the missing policies would only validate assumptions. Normal/negative validator tests must be written against agreed independent expected values when the artifacts exist.

### Supplementary NGO-04 Decimal check — not substitute evidence

The existing `docs/design/ngo-04-budget-vs-actual-sample.csv` has nine detail rows and two grant totals. Independently summed using Decimal, with groups kept separate by grant, currency and period:

| Currency/grant | Budget | Commitment | Actual | Available | Received, separately |
|---|---:|---:|---:|---:|---:|
| USD / GR-2026-001 | 100,000.00 | 15,500.00 | 50,070.00 | 34,430.00 | 60,000.00 |
| EUR / GR-2026-002 | 50,000.00 | 4,550.00 | 23,830.00 | 21,620.00 | 25,000.00 |

Every detail and total satisfies budget minus commitment minus Actual equals Available, and each grant total equals its detail sums. Received is blank on detail rows. These aggregate examples do not establish posting eligibility, deduplication, accounting-source traceability or historical correctness.

## 5. Executed commands and actual results

All paths below refer to this audit session. The clean checkout contains the exact audited HEAD; the Compose override only mounts its addons into a one-off container using the existing database service. No persistent database was upgraded or dropped.

| Command/check | Exit/result |
|---|---|
| git status --short --branch; git rev-parse HEAD origin/main main; git rev-list --count origin/main..HEAD | 0; clean initial tree, identical SHAs, zero ahead |
| Existence checks for the two requested artifacts | 1 each, intentionally tested before execution; absent |
| rg search for NGO-16 in tracked docs/scripts/addons | 1; no match, not a validator failure |
| GitHub issue/PR read commands listed below | 0 after network permission; issue/PR states recorded above |
| git log --all --oneline -- [missing artifact paths] | 128; unreadable tree object; all-history conclusion withheld |
| make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff in original working directory | 2; lint/format passed; validation failed on ignored cache-only expense directory |
| git worktree add --detach /private/tmp/ngo16-audit-baseline HEAD | 0; no new branch or source commit |
| make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff in clean checkout | 0; lint, formatting, manifest/test registration, compileall, docs check passed |
| Fresh make test command below | 0; 153 tests, zero failures and zero errors |
| Disposable Odoo shell model/field metadata inspection | 0; source availability recorded in section 3 |
| Native source AST inspection | 0; corrected purchase relation location from nonexistent account_move_line.py to account_invoice.py |
| Synthetic native quantity probe, first attempt | 1; probe used Decimal for native float quantities, causing TypeError; no product defect inferred |
| Corrected synthetic probe with native float quantities; separate Decimal financial counterexamples | 0; draft=4, posted=4, cancel=0; premature release=400; credit/release open=0 then 20 |
| Independent NGO-04 Decimal row/subtotal recalculation | 0; all nine details and two totals reconcile |
| python3 -m compileall -q addons scripts | 0 |
| make docs-check; git diff --check | 0 initially and after audit documentation; final results below |
| git diff --no-index --check /dev/null [each new audit document] | Initial report check exit 3 exposed Markdown hard-break trailing spaces; removed them. Final checks exit 1 because new-file diffs exist, with no whitespace diagnostics for either document. |
| Missing NGO-16 validator and its positive/negative tests | Not run: files do not exist; no claimed pass |
| Baked-image build, runtime/concurrency/upgrade rehearsal scripts | Not run in this audit: no addon/schema changes; fresh baseline tests and source inspection do not establish full CI or NGO-16 financial correctness |

GitHub reads (executed individually; all returned exit 0 after network access was allowed):

```bash
gh issue view 21 --json number,title,body,state,url,comments
gh issue view 20 --json number,title,body,state,url
gh issue view 17 --json number,title,body,state,url
gh issue view 4 --json number,title,body,state,url
gh pr list --state all --limit 30 --json number,title,state,headRefName,headRefOid,baseRefName,mergedAt,url
```

Fresh baseline test command (executed from /private/tmp/ngo16-audit-baseline):

```bash
make test TEST_DB=ngo_test_ngo16_audit COMPOSE='docker compose --project-directory /Users/bp-keo/Downloads/odoo20-ngo-starter -f /Users/bp-keo/Downloads/odoo20-ngo-starter/compose.yaml -f /private/tmp/ngo16-audit-override.yaml'
```

The override used:

```yaml
services:
  odoo:
    volumes:
      - /private/tmp/ngo16-audit-baseline/addons:/mnt/extra-addons:ro
```

### Decimal recalculation reproduction

Executed as an inline Python check in the original repository; every expected subtotal was derived from details, never copied from the grant-total row:

```python
import csv
from collections import defaultdict
from decimal import Decimal

fields = ("allocated_budget", "outstanding_commitments", "actual_expenditure", "available_budget")
totals = defaultdict(lambda: {name: Decimal("0") for name in fields})
with open("docs/design/ngo-04-budget-vs-actual-sample.csv", newline="") as source:
    for row in csv.DictReader(source):
        key = (row["grant_reference"], row["currency"], row["reporting_period"])
        values = {name: Decimal(row[name]) for name in fields}
        assert values[fields[0]] - values[fields[1]] - values[fields[2]] == values[fields[3]]
        if row["row_type"] == "line":
            for name in fields:
                totals[key][name] += values[name]
            assert not row["donor_funding_received"]
        else:
            assert values == totals[key]
```

### Native draft-bill probe reproduction

This executes the inspected method against synthetic records, not an ORM accounting integration test. Native quantities use floats; the independent financial examples use Decimal. The corrected probe below exited 0:

```bash
docker compose exec -T odoo python3 - <<'PY'
import ast
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

path = Path('/usr/lib/python3/dist-packages/odoo/addons/purchase/models/purchase_order_line.py')
method = next(node for node in ast.walk(ast.parse(path.read_text()))
              if isinstance(node, ast.FunctionDef) and node.name == '_prepare_qty_invoiced')
method.decorator_list = []
namespace = {'defaultdict': defaultdict}
exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])),
             str(path), 'exec'), namespace)

class Line:
    uom_id = None
    def __init__(self, state):
        self.state = state
    def _get_invoice_lines(self):
        return [SimpleNamespace(
            move_id=SimpleNamespace(state=self.state, payment_state='not_paid', move_type='in_invoice'),
            product_uom_id=SimpleNamespace(_compute_quantity=lambda qty, uom: qty), quantity=4.0)]

for state, expected in [('draft', 4.0), ('posted', 4.0), ('cancel', 0.0)]:
    line = Line(state)
    assert namespace['_prepare_qty_invoiced']([line])[line] == expected
assert Decimal('1000') * (Decimal('10') - Decimal('4')) / Decimal('10') == Decimal('600')
assert max(Decimal('0'), Decimal('100') - Decimal('60') - Decimal('40')) == Decimal('0')
assert max(Decimal('0'), Decimal('100') - Decimal('40') - Decimal('40')) == Decimal('20')
PY
```

## 6. Engineering review score

This is the requester's six-criterion rubric, informed by [Google's review guidance](https://google.github.io/eng-practices/review/reviewer/looking-for.html), not a Google-defined certification or numeric scoring scheme. [OCA contribution guidance](https://github.com/OCA/odoo-community.org/blob/master/website/Contribution/CONTRIBUTING.rst) informs review of clarity, conventions, tests and module boundaries; older framework API examples do not override the inspected Odoo 20 runtime or repository conventions.

| Criterion | Earned / maximum | Evidence basis |
|---|---:|---|
| Requirements & correctness | 0/5 | No NGO-16 field/source/formula/filter/cutoff contract; unresolved dependency policies |
| Regression protection | 0/5 | No NGO-16 regressions; existing grant/project tests do not cover absent reporting behavior |
| Test effectiveness | 0/5 | No worksheet, validator or executed NGO-16 negative tests |
| Security & data integrity | 0/5 | Existing boundaries tested, but no NGO-16 aggregation/attribution authorization to assess |
| Maintainability | 0/5 | No delivered NGO-16 implementation/contract to assess; absence earns no points |
| Verification evidence | 0/5 | Baseline verification is reproducible but cannot prove an absent NGO-16 artifact correct |
| **Total** | **0/30** | No artifact points earned; BLOCKED is not a claim that six implemented components failed |

## 7. Fixes, preserved behavior and remaining gates

**Confirmed fixes:** documentation of missing evidence, exact branch/dependency boundary, financial counterexamples and executed verification results. No application defect was repaired under NGO-16 because no NGO-16 application or validator exists. No existing financial policy was silently changed. No regression test was manufactured around an invented contract.

**Preserved:** all tracked application models, fields, workflows, views, ACLs, accounting source files, existing tests and CI configuration. Tests created only a new disposable database; source probes used synthetic objects, not authoritative accounting transactions. Ignored cache directories remain untouched. Nothing was committed, pushed or published.

**Required next decisions/evidence:** deliver the actual NGO-16 contract/worksheet/validator; select exact dependency versions and reconcile model ownership; approve source-line attribution, tax and currency policy; define credit/release semantics, payment/receipt matching and historical cutoff behavior; execute independently expected normal/negative/reversal/cutoff/security scenarios. No unsupported multi-currency aggregate is acceptable.

## 8. Alignment and final review

| Link | Status |
|---|---|
| Issue ↔ NGO-16 design | Not aligned: open issue, missing design |
| Design ↔ worksheet | Blocked: both absent |
| Worksheet ↔ validator/code | Blocked: worksheet and validator absent |
| Code ↔ tests | Blocked for NGO-16; 153 passing baseline tests apply only to existing grants/projects |
| Tests ↔ PR | No NGO-16 PR or CI evidence; open dependency PRs are not substitutes |

Final review completed: a separate review-focused agent read every line of both new documents, checked financial/security conclusions and source references, and found no actionable issues. The main agent corrected trailing whitespace caught by explicit checks of the untracked files. No application changes were required.

Post-documentation verification: `make devlog` exited 0; `make docs-check` exited 0 with zero code files and two documents checked; `python3 -m compileall -q addons scripts` exited 0; `git diff --check` exited 0. The clean checkout with both final audit documents also passed `make quality RUFF=/private/tmp/ngo-ci-tools/bin/ruff` (exit 0). No-index checks of each new document reported no whitespace diagnostics (exit 1 indicates that the new-file diff exists). Only the audit record and daily log are untracked; no tracked application files changed.

The financial verification verdict remains **BLOCKED** until the missing artifacts and policies can be independently tested; this audit does not mark Issue #21 complete.
