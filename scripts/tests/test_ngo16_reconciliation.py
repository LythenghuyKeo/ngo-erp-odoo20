"""Independent financial examples and rejection regressions for NGO-16."""

import copy
import csv
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal, localcontext
from pathlib import Path

from scripts.ci import verify_ngo16_reconciliation as check


def fact(kind, identifier, parent="", **values):
    row = dict.fromkeys(check.FIELDS, "")
    row.update(
        record_type=kind,
        id=identifier,
        parent_id=parent,
        company="COMPANY1",
        currency="USD",
        places="2",
        as_of="2026-11-21",
        extracted_on="2026-11-21",
        mode="current",
    )
    row.update(values)
    if kind in {"bill", "credit", "reversal"}:
        row.update(
            move_type={"bill": "in_invoice", "credit": "in_refund", "reversal": "in_refund"}[kind],
            account_id="EXPENSE1",
            account_kind="expense",
            eligibility_ref="POLICY1",
        )
    return row


def baseline():
    """Literal oracle: 500 - 40 posted Actual - 80 open = 380 available."""
    approval = dict(approval_ref="APP1", approval_actor="USER1", approved_on="2026-01-01")
    return [
        fact(
            "grant",
            "G",
            source_id="ngo.grant:1",
            state="active",
            amount="1000",
            start="2026-01-01",
            end="2026-12-31",
            approval_role="grant_approver",
            **approval,
        ),
        fact(
            "allocation",
            "A",
            "G",
            source_id="ngo.project.grant.allocation:1",
            state="approved",
            project="P",
            start="2026-01-01",
            end="2026-12-31",
            amount="800",
            approval_role="funding_approver",
            **approval,
        ),
        fact(
            "budget",
            "L",
            "A",
            source_id="ngo.budget.line:1",
            state="approved",
            category="TRAVEL",
            amount="500",
            approval_role="funding_approver",
            **approval,
        ),
        fact(
            "commitment",
            "K",
            "L",
            source_id="purchase.order.line:1",
            state="purchase",
            date="2026-02-01",
            amount="120",
            nonrecoverable_tax="0",
            recoverable_tax="0",
        ),
        fact(
            "bill",
            "B",
            "L",
            source_id="account.move.line:1",
            state="posted",
            date="2026-03-01",
            commitment_id="K",
            eligible="yes",
            amount="40",
            nonrecoverable_tax="0",
            recoverable_tax="0",
        ),
        fact(
            "payment",
            "P",
            "B",
            source_id="cash.settlement:1",
            state="posted",
            date="2026-04-01",
            amount="15",
        ),
        fact(
            "receipt",
            "R",
            "G",
            source_id="donor.receipt:1",
            state="posted",
            date="2026-01-01",
            amount="100",
        ),
        fact(
            "expected_budget",
            "EL",
            "L",
            expected_budget="500",
            expected_open="80",
            expected_actual="40",
            expected_paid="15",
            expected_available="380",
            expected_overbilled="0",
        ),
        fact(
            "expected_grant",
            "EG",
            "G",
            expected_award="1000",
            expected_allocation="800",
            expected_budget="500",
            expected_open="80",
            expected_actual="40",
            expected_paid="15",
            expected_received="100",
            expected_available="380",
            expected_overbilled="0",
        ),
    ]


def record(rows, identifier):
    return next(row for row in rows if row["id"] == identifier)


def expectations(rows, **values):
    for identifier in ("EL", "EG"):
        record(rows, identifier).update(
            {f"expected_{name}": value for name, value in values.items()}
        )


class ReconciliationCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "worksheet.csv"

    def write(self, rows, header=None):
        with self.path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=header or check.FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return self.path

    def sample_rows(self):
        with check.DEFAULT_WORKSHEET.open(newline="") as stream:
            return list(csv.DictReader(stream))

    def rejected(self, rows, message):
        with self.assertRaisesRegex(check.ReconciliationError, message):
            check.verify(self.write(rows))

    def test_sample_when_reconciled_matches_independent_literal_totals(self):
        totals = check.verify()
        self.assertEqual(
            totals["grants"]["G1"],
            {
                "award": Decimal("2000"),
                "allocation": Decimal("1500"),
                "budget": Decimal("1100"),
                "open": Decimal("200"),
                "actual": Decimal("368"),
                "paid": Decimal("85"),
                "received": Decimal("650"),
                "available": Decimal("532"),
                "overbilled": Decimal("40"),
            },
        )
        self.assertEqual(totals["budgets"]["B3"]["open"], Decimal("0"))
        self.assertEqual(totals["grants"]["G2"]["available"], Decimal("-10"))

    def test_partial_bill_when_posted_converts_once_and_cash_is_separate(self):
        totals = check.verify(self.write(baseline()))["budgets"]["L"]
        self.assertEqual(totals["open"], Decimal("80"))
        self.assertEqual(totals["actual"], Decimal("40"))
        self.assertEqual(totals["available"], Decimal("380"))
        self.assertEqual(totals["paid"], Decimal("15"))

    def test_bill_when_draft_or_cancelled_does_not_release_obligation(self):
        for state in ("draft", "cancel"):
            with self.subTest(state=state):
                rows = baseline()
                record(rows, "B")["state"] = state
                rows.remove(record(rows, "P"))
                expectations(rows, open="120", actual="0", paid="0", available="380")
                totals = check.verify(self.write(rows))["budgets"]["L"]
                self.assertEqual(totals["open"], Decimal("120"))
                self.assertEqual(totals["actual"], Decimal("0"))

    def test_tax_when_nonrecoverable_counts_and_recoverable_does_not(self):
        rows = baseline()
        record(rows, "K").update(amount="100", nonrecoverable_tax="20", recoverable_tax="30")
        record(rows, "B").update(amount="30", nonrecoverable_tax="10", recoverable_tax="15")
        record(rows, "K")["tax_ref"] = "TAX_PO1"
        record(rows, "B")["tax_ref"] = "TAX_BILL1"
        totals = check.verify(self.write(rows))["budgets"]["L"]
        self.assertEqual(totals["actual"], Decimal("40"))
        self.assertEqual(totals["open"], Decimal("80"))

    def test_ineligible_expense_when_paid_has_cash_but_no_actual_or_conversion(self):
        rows = baseline()
        record(rows, "B")["eligible"] = "no"
        expectations(rows, open="120", actual="0", available="380")
        totals = check.verify(self.write(rows))["budgets"]["L"]
        self.assertEqual(totals["paid"], Decimal("15"))
        self.assertEqual(totals["actual"], Decimal("0"))

    def test_overbilling_when_posted_keeps_full_actual_and_negative_available(self):
        rows = baseline()
        record(rows, "B")["amount"] = "600"
        expectations(rows, open="0", actual="600", available="-100", overbilled="480")
        totals = check.verify(self.write(rows))["budgets"]["L"]
        self.assertEqual(totals["actual"], Decimal("600"))
        self.assertEqual(totals["overbilled"], Decimal("480"))

    def test_classification_when_manual_journal_nonexpense_or_tax_unproven_rejects(self):
        for changes, message in (
            ({"move_type": "entry"}, "unsupported accounting move type"),
            ({"account_kind": "other"}, "expense account"),
            ({"account_id": ""}, "required"),
            ({"eligibility_ref": ""}, "required"),
            ({"nonrecoverable_tax": "5"}, "tax requires explicit source evidence"),
            ({"tax_ref": "UNSUPPORTED"}, "tax requires explicit source evidence"),
        ):
            with self.subTest(changes=changes):
                rows = baseline()
                record(rows, "B").update(changes)
                self.rejected(rows, message)

    def test_credit_when_open_reduces_actual_and_restores_unreleased_obligation(self):
        rows = baseline()
        rows.append(
            fact(
                "credit",
                "C",
                "L",
                reference_id="B",
                source_id="account.move.line:2",
                state="posted",
                date="2026-04-01",
                eligible="yes",
                amount="10",
                nonrecoverable_tax="0",
                recoverable_tax="0",
            )
        )
        expectations(rows, actual="30", open="90")
        totals = check.verify(self.write(rows))["budgets"]["L"]
        self.assertEqual(totals["open"], Decimal("90"))
        self.assertEqual(totals["actual"], Decimal("30"))

    def test_final_closure_when_credit_posted_later_does_not_reopen(self):
        rows = baseline()
        rows.append(
            fact(
                "closure",
                "X",
                "K",
                source_id="ngo.closure:1",
                state="released",
                date="2026-04-01",
                amount="0",
                approval_ref="CLOSE1",
                approval_actor="USER2",
                approval_role="funding_approver",
                approved_on="2026-04-01",
            )
        )
        rows.append(
            fact(
                "credit",
                "C",
                "L",
                reference_id="B",
                source_id="account.move.line:2",
                state="posted",
                date="2026-05-01",
                eligible="yes",
                amount="10",
                nonrecoverable_tax="0",
                recoverable_tax="0",
            )
        )
        expectations(rows, actual="30", open="0", available="470")
        self.assertEqual(check.verify(self.write(rows))["budgets"]["L"]["open"], Decimal("0"))

    def test_reversal_when_full_reverses_cost_without_reversing_cash(self):
        rows = baseline()
        rows.append(
            fact(
                "reversal",
                "REV",
                "L",
                reference_id="B",
                source_id="account.move.line:2",
                state="posted",
                date="2026-04-01",
                eligible="yes",
                amount="40",
                nonrecoverable_tax="0",
                recoverable_tax="0",
            )
        )
        expectations(rows, actual="0", open="120")
        self.assertEqual(check.verify(self.write(rows))["budgets"]["L"]["paid"], Decimal("15"))

    def test_credit_when_draft_or_cancelled_has_no_financial_effect(self):
        for state in ("draft", "cancel"):
            with self.subTest(state=state):
                rows = baseline()
                rows.append(
                    fact(
                        "credit",
                        "C",
                        "L",
                        reference_id="B",
                        source_id="account.move.line:2",
                        state=state,
                        date="2026-04-01",
                        eligible="yes",
                        amount="30",
                        nonrecoverable_tax="0",
                        recoverable_tax="0",
                    )
                )
                self.assertEqual(
                    check.verify(self.write(rows))["budgets"]["L"]["actual"], Decimal("40")
                )

    def test_correction_when_budget_or_expense_account_differs_rejects(self):
        for changes in ({"parent_id": "B2"}, {"account_id": "OTHER"}):
            with self.subTest(changes=changes):
                rows = self.sample_rows()
                record(rows, "CREDIT1").update(changes)
                self.rejected(rows, "correction attribution mismatch")

    def test_closure_when_duplicated_or_release_later_rejects(self):
        rows = self.sample_rows()
        duplicate = copy.deepcopy(record(rows, "CLOSE3"))
        duplicate.update(id="CLOSE_DUP", source_id="ngo.closure:999")
        rows.append(duplicate)
        self.rejected(rows, "duplicate final closure")
        rows = self.sample_rows()
        record(rows, "RELEASE3").update(date="2026-09-01", approved_on="2026-09-01")
        self.rejected(rows, "partial release follows final closure")

    def test_funding_dimension_when_duplicate_project_or_category_rejects(self):
        for identifier in ("A1", "B1"):
            with self.subTest(identifier=identifier):
                rows = self.sample_rows()
                duplicate = copy.deepcopy(record(rows, identifier))
                duplicate.update(id="DUP", source_id=duplicate["source_id"].split(":")[0] + ":999")
                rows.append(duplicate)
                self.rejected(rows, "duplicate funding dimension")

    def test_receipts_when_changed_do_not_change_available_or_actual(self):
        rows = baseline()
        record(rows, "R")["amount"] = "1"
        record(rows, "EG")["expected_received"] = "1"
        totals = check.verify(self.write(rows))["grants"]["G"]
        self.assertEqual(totals["available"], Decimal("380"))
        self.assertEqual(totals["actual"], Decimal("40"))

    def test_cash_when_refunded_and_repaid_uses_net_settlement(self):
        rows = baseline()
        rows.append(
            fact(
                "payment_refund",
                "RF",
                "P",
                source_id="cash.refund:1",
                state="posted",
                date="2026-05-01",
                amount="15",
            )
        )
        rows.append(
            fact(
                "payment",
                "P2",
                "B",
                source_id="cash.settlement:2",
                state="posted",
                date="2026-06-01",
                amount="40",
            )
        )
        expectations(rows, paid="40")
        self.assertEqual(check.verify(self.write(rows))["budgets"]["L"]["paid"], Decimal("40"))

    def test_input_when_reordered_produces_identical_totals(self):
        expected = check.verify(self.write(baseline()))
        self.assertEqual(check.verify(self.write(list(reversed(baseline())))), expected)

    def test_reference_when_cost_precedes_orphaned_budget_rejects_cleanly(self):
        rows = baseline()
        record(rows, "L")["parent_id"] = "MISSING"
        bill = record(rows, "B")
        rows.remove(bill)
        rows.insert(0, bill)
        self.rejected(rows, "missing or wrong-type reference")

    def test_release_when_approval_predates_commitment_rejects(self):
        rows = baseline()
        rows.append(
            fact(
                "release",
                "REL",
                "K",
                source_id="ngo.release:1",
                state="approved",
                amount="40",
                date="2026-05-01",
                approval_ref="REL1",
                approval_actor="USER2",
                approval_role="funding_approver",
                approved_on="2026-01-15",
            )
        )
        expectations(rows, open="40", available="420")
        self.rejected(rows, "approval predates parent")

    def test_precision_when_decimal_context_changed_still_reconciles_exactly(self):
        rows = baseline()
        for row in rows:
            row["places"] = "3"
        record(rows, "K")["amount"] = "120.125"
        record(rows, "B")["amount"] = "40.125"
        expectations(rows, actual="40.125", available="379.875")
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(
                check.verify(self.write(rows))["budgets"]["L"]["actual"], Decimal("40.125")
            )

    def test_zero_decimal_currency_when_integral_amounts_reconciles(self):
        rows = baseline()
        for row in rows:
            row.update(currency="JPY", places="0")
        self.assertEqual(check.verify(self.write(rows))["grants"]["G"]["available"], Decimal("380"))

    def test_expected_totals_when_each_measure_tampered_genuinely_reject(self):
        for identifier, measures in (("EL", check.BUDGET_MEASURES), ("EG", check.MEASURES)):
            for name in measures:
                with self.subTest(row=identifier, measure=name):
                    rows = baseline()
                    record(rows, identifier)[f"expected_{name}"] = "999"
                    self.rejected(rows, f"expected {name} does not reconcile")

    def test_expectations_when_missing_duplicate_or_wrong_parent_reject(self):
        rows = baseline()
        rows.remove(record(rows, "EL"))
        self.rejected(rows, "missing independent expected")
        rows = baseline()
        duplicate = copy.deepcopy(record(rows, "EG"))
        duplicate["id"] = "EG2"
        rows.append(duplicate)
        self.rejected(rows, "duplicate expected total")
        record(rows, "EG2")["parent_id"] = "L"
        self.rejected(rows, "wrong-type reference")

    def test_amount_when_invalid_negative_nonfinite_or_excess_precision_rejects(self):
        for value in (
            "",
            "-1",
            "NaN",
            "Infinity",
            "1e3",
            "True",
            " 40",
            "40.001",
            "01",
            "1000000000000",
        ):
            with self.subTest(value=value):
                rows = baseline()
                record(rows, "B")["amount"] = value
                self.rejected(rows, "required|negative|decimal|whitespace|precision")

    def test_metadata_when_company_currency_or_precision_mismatches_rejects(self):
        for field, value in (("company", "OTHER"), ("currency", "EUR"), ("places", "3")):
            with self.subTest(field=field):
                rows = baseline()
                record(rows, "B")[field] = value
                self.rejected(rows, "company/currency/snapshot mismatch")

    def test_dates_when_historical_future_or_invalid_reject(self):
        for field, value, message in (
            ("as_of", "2026-10-31", "historical cutoff"),
            ("mode", "historical", "historical mode"),
            ("date", "2026-12-01", "future-dated"),
            ("date", "2026-02-30", "invalid calendar"),
            ("date", "20260301", "invalid ISO"),
            ("date", "2025-12-31", "predates parent"),
        ):
            with self.subTest(field=field, value=value):
                rows = baseline()
                record(rows, "B")[field] = value
                self.rejected(rows, message)

    def test_window_when_cost_on_boundary_counts_and_outside_rejects(self):
        rows = baseline()
        record(rows, "B")["date"] = "2026-11-21"
        record(rows, "P")["date"] = "2026-11-21"
        check.verify(self.write(rows))
        record(rows, "A")["end"] = "2026-02-28"
        self.rejected(rows, "outside allocation window")

    def test_approval_when_missing_wrong_role_or_legacy_state_rejects(self):
        for identifier, field, value, message in (
            ("G", "approval_ref", "", "required"),
            ("L", "approval_actor", "", "required"),
            ("L", "approval_role", "grant_approver", "authority"),
            ("G", "state", "legacy_active", "state"),
            ("A", "approved_on", "2026-11-22", "future-dated"),
        ):
            with self.subTest(identifier=identifier, field=field):
                rows = baseline()
                record(rows, identifier)[field] = value
                self.rejected(rows, message)

    def test_duplicates_when_record_or_source_reused_rejects(self):
        rows = baseline()
        rows.append(copy.deepcopy(record(rows, "B")))
        self.rejected(rows, "duplicate record id")
        rows[-1]["id"] = "B2"
        self.rejected(rows, "duplicate source")
        rows[-1]["source_id"] = "account.move.line:1:split"
        self.rejected(rows, "source namespace")

    def test_reference_when_wrong_parent_namespace_or_bill_commitment_rejects(self):
        for field, value, message in (
            ("parent_id", "G", "wrong-type reference"),
            ("parent_id", "MISSING", "wrong-type reference"),
            ("commitment_id", "G", "wrong-type reference"),
            ("source_id", "account.payment:1", "source namespace"),
            ("eligible", "maybe", "eligibility"),
        ):
            with self.subTest(field=field):
                rows = baseline()
                record(rows, "B")[field] = value
                self.rejected(rows, message)

    def test_credit_when_cumulative_exceeds_original_or_reversal_partial_rejects(self):
        rows = baseline()
        credit = fact(
            "credit",
            "C",
            "L",
            reference_id="B",
            source_id="account.move.line:2",
            state="posted",
            date="2026-04-01",
            eligible="yes",
            amount="30",
            nonrecoverable_tax="0",
            recoverable_tax="0",
        )
        rows.append(credit)
        other = copy.deepcopy(credit)
        other.update(id="C2", source_id="account.move.line:3")
        rows.append(other)
        self.rejected(rows, "cumulative credits")
        rows.pop()
        credit["record_type"] = "reversal"
        self.rejected(rows, "reverse full original")

    def test_release_when_exceeds_obligation_or_cancel_lacks_closure_rejects(self):
        rows = baseline()
        rows.append(
            fact(
                "release",
                "REL",
                "K",
                source_id="ngo.release:1",
                state="approved",
                amount="121",
                date="2026-05-01",
                approval_ref="REL1",
                approval_actor="USER2",
                approval_role="funding_approver",
                approved_on="2026-05-01",
            )
        )
        self.rejected(rows, "partial releases exceed")
        rows = baseline()
        record(rows, "K")["state"] = "cancel"
        self.rejected(rows, "requires approved cancellation closure")

    def test_cash_when_settlement_or_refund_exceeds_source_rejects(self):
        rows = baseline()
        record(rows, "P")["amount"] = "41"
        self.rejected(rows, "net cash settlements exceed")
        rows = baseline()
        rows.append(
            fact(
                "payment_refund",
                "RF",
                "P",
                source_id="cash.refund:1",
                state="posted",
                date="2026-05-01",
                amount="16",
            )
        )
        self.rejected(rows, "refunds exceed settlement")
        rows = baseline()
        rows.append(
            fact(
                "receipt_refund",
                "RF",
                "R",
                source_id="donor.refund:1",
                state="posted",
                date="2026-05-01",
                amount="101",
            )
        )
        self.rejected(rows, "donor refunds exceed")

    def test_ceiling_when_allocations_or_budgets_exceed_parent_rejects(self):
        rows = baseline()
        record(rows, "A")["amount"] = "1001"
        self.rejected(rows, "allocations exceed")
        rows = baseline()
        record(rows, "L")["amount"] = "801"
        self.rejected(rows, "budgets exceed")

    def test_schema_when_empty_header_extra_columns_or_unused_fields_rejects(self):
        for text in (
            "",
            ",".join(check.FIELDS) + "\n",
            "bad,header\n",
            ",".join(check.FIELDS + ["extra"]) + "\n",
        ):
            with self.subTest(text=text[:20]):
                self.path.write_text(text)
                with self.assertRaises(check.ReconciliationError):
                    check.verify(self.path)
        rows = baseline()
        record(rows, "B")["project"] = "UNUSED"
        self.rejected(rows, "unused field")
        self.write(baseline())
        with self.path.open("a") as stream:
            stream.write("\n")
        with self.assertRaisesRegex(check.ReconciliationError, "column count"):
            check.verify(self.path)

    def test_cli_when_expected_wrong_returns_failure_without_traceback(self):
        rows = baseline()
        record(rows, "EG")["expected_actual"] = "999"
        run = subprocess.run(
            [
                sys.executable,
                str(check.ROOT / "scripts/ci/verify_ngo16_reconciliation.py"),
                str(self.write(rows)),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(run.returncode, 1)
        self.assertIn("NGO16_INVALID", run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        self.assertNotIn("999", run.stderr)

    def test_cli_when_sample_valid_returns_success_and_missing_file_fails(self):
        command = [sys.executable, str(check.ROOT / "scripts/ci/verify_ngo16_reconciliation.py")]
        good = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("NGO16_OK", good.stdout)
        bad = subprocess.run(
            command + [str(self.path)], capture_output=True, text=True, check=False
        )
        self.assertEqual(bad.returncode, 1)
        self.assertNotIn(str(self.path), bad.stderr)


if __name__ == "__main__":
    unittest.main()
