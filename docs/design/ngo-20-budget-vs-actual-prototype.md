# NGO-20: Budget vs Actual Prototype

Issue: [#25](https://github.com/LythenghuyKeo/ngo-erp-odoo20/issues/25). Status: documentation, a fictional event timeline and a standard-library check. This is a prototype, not an Odoo report, model or screen.

## 1. Decision

NGO-20 extends the [NGO-16 contract](ngo-16-financial-reporting-contract.md) instead of adding a second calculator. The new check calls the NGO-16 `read_rows`, `validate_relationships` and `calculate` functions, so there is one formula. NGO-16 stays the authority. If the two ever disagree, NGO-16 wins and this prototype is wrong. The later implementation issue (NGO-21) can use these stages as its test oracle.

## 2. Formula (unchanged from NGO-16)

```text
Available = Approved budget - Actual - sum(Open commitments)
Open      = 0 if final closure, else max(0, Cost - Billed - Released)
Actual    = posted eligible bills - linked posted credits and reversals
```

- **No double counting.** A posted bill moves value from Open to Actual once. Available does not change at conversion (stage 2).
- **Cash is not spending.** Paid, cash refunds, donor receipts and donor refunds change only Paid or Received (stages 4, 8, 9, 10).
- **Draft and cancelled bills count as zero** (stage 3).

## 3. Files

| File | Role |
|---|---|
| `docs/examples/ngo-20-budget-vs-actual-events.csv` | Fictional NGO-16 worksheet in event order. It also carries the NGO-16 final expected rows, so the whole file passes the NGO-16 validator. |
| `docs/examples/ngo-20-stage-expectations.csv` | Hand-computed literal Open, Actual, Paid, Received, Available and Overbilled after chosen events. |
| `scripts/ci/verify_ngo20_event_timeline.py` | Verifies the full worksheet with NGO-16, then replays each prefix of events and compares it with the literal stage values. |
| `scripts/tests/test_ngo20_event_timeline.py` | Scenario and rejection tests. |

A stage is the worksheet truncated after one record (`after_id`) and checked as a normal current-state snapshot. Stages must follow record order and the last stage must anchor the last event. A stage cannot sit between a cancelled purchase line and its closure, because NGO-16 rejects a cancelled obligation without an approved closure.

## 4. Fixture walkthrough

One company, USD, 2 decimals. Budget L1 is 1,000 (award 5,000, allocation 3,000).

| Stage | Event | Open | Actual | Paid | Received | Available | Overbilled |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Approved budget only | 0 | 0 | 0 | 0 | 1,000 | 0 |
| 1 | PO1 confirmed: 350 net + 50 non-recoverable tax = 400 (70 recoverable VAT excluded) | 400 | 0 | 0 | 0 | 600 | 0 |
| 2 | BILL1 posted: 150 + 20 tax = 170 | 230 | 170 | 0 | 0 | 600 | 0 |
| 3 | Draft and cancelled bills | 230 | 170 | 0 | 0 | 600 | 0 |
| 4 | Cash 200 paid (gross, includes recoverable VAT) | 230 | 170 | 200 | 0 | 600 | 0 |
| 5 | Credit 30 before any release | 260 | 140 | 200 | 0 | 600 | 0 |
| 6 | Partial release 60 | 200 | 140 | 200 | 0 | 660 | 0 |
| 7 | BILL2 100 | 100 | 240 | 200 | 0 | 660 | 0 |
| 8 | Cash refund 20 | 100 | 240 | 180 | 0 | 660 | 0 |
| 9 | Donor receipt 700 | 100 | 240 | 180 | 700 | 660 | 0 |
| 10 | Donor refund 50 | 100 | 240 | 180 | 650 | 660 | 0 |
| 11 | Final release of the remainder | 0 | 240 | 180 | 650 | 760 | 0 |
| 12 | Credit 40 after final release | 0 | 200 | 180 | 650 | 800 | 0 |
| 13 | PO2 100 confirmed | 100 | 200 | 180 | 650 | 700 | 0 |
| 14 | BILL3 130 (overbilled by 30) | 0 | 330 | 180 | 650 | 670 | 30 |
| 15 | PO3 50 cancelled with a retained posted bill 20 | 0 | 350 | 180 | 650 | 650 | 30 |

Reading the key rows:

- **Stage 5.** A credit lowers Actual by 30 and restores 30 of the obligation, so Available stays 600. Credits do not create free budget while the obligation is still open.
- **Stage 11 to 12.** After a final release, a later credit lowers Actual but never reopens the obligation. Available rises by 40.
- **Stage 14.** Overbilling is real cost. Actual keeps the full 130 and Available falls below what the commitment alone implied. Nothing is clamped.
- **Stage 15.** The cancelled 50 never counts. Only the posted 20 bill does.

## 5. Currency and conversion assumptions

- **Conversion** means a purchase commitment becoming a posted vendor bill, not a currency change.
- One company and one currency per worksheet, with declared decimal places. No FX, no cross-currency totals. A multi-currency design needs its own contract first.
- Commitments and bills use the same cost basis: net plus documented non-recoverable tax. Recoverable VAT is excluded from Actual and Open, but cash paid includes it.
- Only current state. The stages are prefixes of one current snapshot, not a historical ledger. They prove the arithmetic order of events, not that Odoo can rebuild past balances.

## 6. Edge cases covered

| Case | Stage | Expected behavior |
|---|---:|---|
| Partial invoice | 2, 7 | Obligation reduced by billed cost, no double count |
| Draft or cancelled bill | 3 | No effect |
| Cash paid | 4 | Paid only |
| Credit while obligation open | 5 | Actual falls, Open rises, Available unchanged |
| Partial then final release | 6, 11 | Open falls, Available rises |
| Credit after final release | 12 | Open stays 0, Actual falls |
| Cash and donor refunds | 8, 10 | Paid or Received only |
| Overbilling | 14 | Full Actual, Overbilled reported |
| Cancelled obligation with retained bill | 15 | Bill counts, obligation cleared |

Rejections (tampered expected values, stage order, unknown anchor, missing closure, unanchored last event, a credit moved before its bill) are covered in the tests. The whole-file NGO-16 check accepts any record order, so the reordered credit is caught by the stage replay, not by NGO-16. Stage values cover one budget and are not checked against this table automatically.

## 7. Out of scope and limits

- No production report, UI, Odoo model, ACL change, export or migration.
- No access-control, company-isolation or tax-eligibility checks. A passing check proves arithmetic and links over fictional data only.
- Reading one local file with the standard library. No ORM, SQL, `sudo()`, writes or network.

## 8. Verification

```bash
python3 scripts/ci/verify_ngo20_event_timeline.py
python3 -m unittest discover -s scripts/tests -p 'test_ngo20_event_timeline.py' -v
make reconciliation-check
```
