"""Replay the NGO-20 fictional event timeline through the NGO-16 formulas; never touch Odoo."""

import argparse
import csv
import sys
from decimal import localcontext
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.ci import verify_ngo16_reconciliation as ngo16

ROOT = ngo16.ROOT
DEFAULT_EVENTS = ROOT / "docs/examples/ngo-20-budget-vs-actual-events.csv"
DEFAULT_STAGES = ROOT / "docs/examples/ngo-20-stage-expectations.csv"
STAGE_FIELDS = (
    "stage after_id budget_id event open actual paid received available overbilled"
).split()
STAGE_MEASURES = ("open", "actual", "paid", "received", "available", "overbilled")
EXPECTED_KINDS = {"expected_budget", "expected_grant"}


def read_stages(path, places):
    stages = []
    with Path(path).open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, strict=True)
        ngo16.require(next(reader, None) == STAGE_FIELDS, "invalid stage expectation header")
        for values in reader:
            line = reader.line_num
            ngo16.require(len(values) == len(STAGE_FIELDS), "invalid stage column count", line)
            data = dict(zip(STAGE_FIELDS, values, strict=True))
            ngo16.require(data["stage"] == str(len(stages)), "stages must count up from 0", line)
            ngo16.require(
                all(data[name] for name in STAGE_FIELDS), "missing stage expectation field", line
            )
            data["amounts"] = {
                name: ngo16.parse_money(data[name], places, True, line) for name in STAGE_MEASURES
            }
            stages.append(data)
    ngo16.require(bool(stages), "empty stage expectations")
    return stages


def replay(events=DEFAULT_EVENTS, stages=DEFAULT_STAGES):
    """Return per-stage totals after each stage matches its literal expectation."""
    with localcontext() as context:
        context.prec = 40
        rows = ngo16.read_rows(events)
        places = int(rows[0]["places"])
        ngo16.verify(events)  # The full timeline must satisfy the NGO-16 contract itself.
        facts = [row for row in rows if row.kind not in EXPECTED_KINDS]
        positions = {row["id"]: index for index, row in enumerate(facts)}
        results, last = [], -1
        for stage in read_stages(stages, places):
            ngo16.require(stage["after_id"] in positions, "stage anchors an unknown record")
            position = positions[stage["after_id"]]
            ngo16.require(position > last, "stage anchors must follow event order")
            last = position
            prefix = facts[: position + 1]
            by_id = {row["id"]: row for row in prefix}
            ngo16.validate_relationships(prefix, by_id)
            totals = ngo16.calculate(prefix, by_id)
            budget = totals["budgets"].get(stage["budget_id"])
            ngo16.require(budget is not None, f"stage {stage['stage']}: unknown budget")
            grant = totals["grants"][by_id[by_id[stage["budget_id"]]["parent_id"]]["parent_id"]]
            actual = {**budget, "received": grant["received"]}
            for name in STAGE_MEASURES:
                ngo16.require(
                    stage["amounts"][name] == actual[name],
                    f"stage {stage['stage']}: {name} does not reconcile",
                )
            ngo16.require(
                budget["available"] == budget["budget"] - budget["actual"] - budget["open"],
                f"stage {stage['stage']}: available breaks the NGO-16 identity",
            )
            results.append({"stage": int(stage["stage"]), **actual})
        ngo16.require(last == len(facts) - 1, "final stage must anchor the last event")
        return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", nargs="?", type=Path, default=DEFAULT_EVENTS)
    parser.add_argument("stages", nargs="?", type=Path, default=DEFAULT_STAGES)
    args = parser.parse_args(argv)
    try:
        results = replay(args.events, args.stages)
    except (ngo16.ReconciliationError, OSError, UnicodeError, csv.Error) as exc:
        message = (
            str(exc)
            if isinstance(exc, ngo16.ReconciliationError)
            else "cannot read valid UTF-8 CSV"
        )
        print(f"NGO20_INVALID: {message}", file=sys.stderr)
        return 1
    print(f"NGO20_OK: {len(results)} stage(s) reconciled")
    return 0


if __name__ == "__main__":
    sys.exit(main())
