# NGO-04: Grant budget and donor reporting design

Issue: [NGO-04 / #4](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/4).
Documentation only; no addon code changes.

## Changes

- Added `docs/design/ngo-04-grant-budget-reporting.md`: financial concepts (allocated budget,
  commitment, actual, payment, donor receipt), proposed budget-line and accounting-link fields,
  currency rules for conversion at the transaction date, availability formulas with worked
  examples, insufficient-budget cases, concurrency and transaction requirements, the Budget vs
  Actual report columns and data sources, the Excel export structure, sample test scenarios and
  open accounting/currency decisions.
- Added `docs/design/ngo-04-budget-vs-actual-sample.csv`: the fictional sample report rows in
  the proposed export column order.
- Changed `scripts/devlog.py` to write the branch name without backticks. On a `docs/…`
  branch, the docs checker read the backticked branch name as a missing repo path and
  failed `make docs-check`; AGENTS.md already says not to backtick such branch names.

## Requester decisions (2026-11-04)

Budget lines per project–grant allocation and expense category; actuals and donor receipts
from Odoo Community Accounting; conversion into the grant currency at the transaction date;
sample as Markdown plus CSV.

## Verification

- Inspected a throwaway container from the pinned image `odoo:20.0-20261015` for the available
  Community addons (`account`, `purchase`, `analytic`, no budget addon), state selections,
  journal-item and payment fields, `res.currency` rate fallback and the cursor isolation level.
  No running stack or database was used.
- Sample totals checked by hand: each row satisfies allocated − commitments − actual =
  available, and grant totals equal the sum of their rows.
- `make quality` and `git diff --check`: results in the daily log for 2026-11-04.
- `make test`: not run — no Python, XML, security or manifest file changed.

## Scope and limitations

The design depends on the NGO-03 allocation model, which is still in open PRs #6 and #7.
All models and fields are proposals; open decisions D1–D16 in the design must be accepted
before implementation issues start.
