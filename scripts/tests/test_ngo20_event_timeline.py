"""Stage-by-stage budget vs actual examples and rejection regressions for NGO-20."""

import contextlib
import csv
import io
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scripts.ci import verify_ngo16_reconciliation as ngo16
from scripts.ci import verify_ngo20_event_timeline as timeline


class TimelineCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stages = {stage["stage"]: stage for stage in timeline.replay()}

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def read(self, path, **kwargs):
        with path.open(newline="", **kwargs) as stream:
            return list(csv.DictReader(stream))

    def write(self, name, rows, fields):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return path

    def events(self, rows):
        return self.write("events.csv", rows, ngo16.FIELDS)

    def stage_file(self, rows):
        return self.write("stages.csv", rows, timeline.STAGE_FIELDS)

    def rejected(self, message, events=None, stages=None):
        with self.assertRaisesRegex(ngo16.ReconciliationError, message):
            timeline.replay(events or timeline.DEFAULT_EVENTS, stages or timeline.DEFAULT_STAGES)

    def test_timeline_when_replayed_reconciles_every_stage(self):
        self.assertEqual(len(self.stages), 16)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(timeline.main([]), 0)

    def test_final_stage_when_compared_agrees_with_ngo16_totals(self):
        totals = ngo16.verify(timeline.DEFAULT_EVENTS)["grants"]["G1"]
        final = self.stages[15]
        for name in timeline.STAGE_MEASURES:
            self.assertEqual(final[name], totals[name], name)

    def test_conversion_when_bill_posts_moves_open_to_actual_without_double_count(self):
        before, after = self.stages[1], self.stages[2]
        self.assertEqual(before["open"] - after["open"], Decimal("170"))
        self.assertEqual(after["actual"] - before["actual"], Decimal("170"))
        self.assertEqual(before["available"], after["available"])

    def test_bills_when_draft_or_cancelled_change_nothing(self):
        self.assertEqual(self.stages[2], {**self.stages[3], "stage": 2})

    def test_cash_when_paid_refunded_or_donor_funded_does_not_change_available(self):
        for stage in (4, 8, 9, 10):
            self.assertEqual(self.stages[stage]["available"], self.stages[stage - 1]["available"])
            self.assertEqual(self.stages[stage]["actual"], self.stages[stage - 1]["actual"])
        self.assertEqual(self.stages[8]["paid"], Decimal("180"))
        self.assertEqual(self.stages[10]["received"], Decimal("650"))

    def test_credit_when_unreleased_restores_obligation_and_keeps_available(self):
        self.assertEqual(self.stages[5]["actual"], Decimal("140"))
        self.assertEqual(self.stages[5]["open"], Decimal("260"))
        self.assertEqual(self.stages[5]["available"], self.stages[4]["available"])

    def test_release_when_partial_then_final_frees_only_the_remainder(self):
        self.assertEqual(self.stages[6]["available"] - self.stages[5]["available"], 60)
        self.assertEqual(self.stages[11]["open"], Decimal("0"))
        self.assertEqual(self.stages[11]["available"], Decimal("760"))

    def test_credit_when_posted_after_final_release_does_not_reopen_obligation(self):
        self.assertEqual(self.stages[12]["open"], Decimal("0"))
        self.assertEqual(self.stages[12]["actual"], Decimal("200"))
        self.assertEqual(self.stages[12]["available"], Decimal("800"))

    def test_overbilling_when_posted_keeps_full_actual_and_reports_overbilled(self):
        self.assertEqual(self.stages[14]["actual"], Decimal("330"))
        self.assertEqual(self.stages[14]["overbilled"], Decimal("30"))
        self.assertEqual(self.stages[14]["open"], Decimal("0"))

    def test_cancellation_when_bill_retained_counts_bill_but_not_cancelled_obligation(self):
        self.assertEqual(self.stages[15]["actual"] - self.stages[14]["actual"], Decimal("20"))
        self.assertEqual(self.stages[15]["open"], Decimal("0"))
        self.assertEqual(self.stages[15]["available"], Decimal("650"))

    def test_available_when_any_stage_equals_budget_minus_actual_minus_open(self):
        for stage in self.stages.values():
            self.assertEqual(stage["available"], Decimal("1000") - stage["actual"] - stage["open"])

    def test_expectation_when_any_measure_tampered_rejects(self):
        for name in timeline.STAGE_MEASURES:
            rows = self.read(timeline.DEFAULT_STAGES)
            rows[5][name] = str(Decimal(rows[5][name]) + 1)
            with self.subTest(name):
                self.rejected(f"stage 5: {name} does not reconcile", stages=self.stage_file(rows))

    def test_stages_when_out_of_order_unknown_or_miscounted_reject(self):
        rows = self.read(timeline.DEFAULT_STAGES)
        swapped = [dict(row) for row in rows]
        swapped[2]["after_id"], swapped[3]["after_id"] = rows[3]["after_id"], rows[2]["after_id"]
        self.rejected("must follow event order", stages=self.stage_file(swapped))
        unknown = [dict(row) for row in rows]
        unknown[1]["after_id"] = "NOPE"
        self.rejected("unknown record", stages=self.stage_file(unknown))
        self.rejected("count up from 0", stages=self.stage_file(rows[1:]))
        self.rejected("empty stage", stages=self.stage_file([]))

    def test_stage_when_cancelled_obligation_lacks_closure_rejects(self):
        rows = self.read(timeline.DEFAULT_STAGES)
        rows[15]["after_id"] = "BILL4"
        self.rejected("requires approved cancellation closure", stages=self.stage_file(rows))

    def test_stages_when_last_event_is_unanchored_rejects(self):
        rows = self.read(timeline.DEFAULT_STAGES)
        self.rejected("final stage must anchor", stages=self.stage_file(rows[:-1]))

    def test_events_when_credit_moved_before_its_bill_no_longer_reconciles(self):
        rows = self.read(timeline.DEFAULT_EVENTS)
        ids = [row["id"] for row in rows]
        rows.insert(ids.index("BILL1"), rows.pop(ids.index("CREDIT1")))
        stages = self.read(timeline.DEFAULT_STAGES)
        self.rejected("stage 2: open", events=self.events(rows), stages=self.stage_file(stages))

    def test_events_when_ngo16_expected_total_tampered_rejects(self):
        rows = self.read(timeline.DEFAULT_EVENTS)
        next(row for row in rows if row["id"] == "EB1")["expected_available"] = "651"
        self.rejected("expected available does not reconcile", events=self.events(rows))

    def test_cli_when_inputs_invalid_or_missing_returns_failure_without_traceback(self):
        rows = self.read(timeline.DEFAULT_STAGES)
        rows[3]["open"] = "1"
        script = Path(timeline.__file__)
        for argv, text in (
            ([str(timeline.DEFAULT_EVENTS), str(self.stage_file(rows))], "NGO20_INVALID"),
            ([str(self.root / "missing.csv")], "NGO20_INVALID"),
        ):
            done = subprocess.run(
                [sys.executable, str(script), *argv], capture_output=True, text=True, check=False
            )
            self.assertEqual(done.returncode, 1)
            self.assertIn(text, done.stderr)
            self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
