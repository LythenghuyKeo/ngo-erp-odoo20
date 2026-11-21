"""Validate the NGO-16 fictional current-state worksheet; never connect to Odoo."""

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKSHEET = ROOT / "docs/examples/ngo-16-reconciliation.csv"
MEASURES = (
    "award",
    "allocation",
    "budget",
    "open",
    "actual",
    "paid",
    "received",
    "available",
    "overbilled",
)
BUDGET_MEASURES = ("budget", "open", "actual", "paid", "available", "overbilled")
COMMON = "record_type id company currency places as_of extracted_on mode".split()
APPROVAL = "approval_ref approval_actor approval_role approved_on".split()
TAX = "nonrecoverable_tax recoverable_tax".split()
CLASSIFICATION = "move_type account_id account_kind eligibility_ref".split()
EXPECTED = [f"expected_{name}" for name in MEASURES]
FIELDS = (
    "record_type id parent_id reference_id commitment_id source_id company currency places "
    "as_of extracted_on mode project category state date start end approval_ref approval_actor "
    "approval_role approved_on eligible move_type account_id account_kind eligibility_ref tax_ref "
    "amount nonrecoverable_tax recoverable_tax " + " ".join(EXPECTED)
).split()

# Required fields beyond COMMON; optional fields are listed separately below.
REQUIRED = {
    "grant": "source_id state start end amount".split() + APPROVAL,
    "allocation": "parent_id source_id state project start end amount".split() + APPROVAL,
    "budget": "parent_id source_id state category amount".split() + APPROVAL,
    "commitment": "parent_id source_id state date amount".split() + TAX,
    "bill": "parent_id source_id state date eligible amount".split() + TAX + CLASSIFICATION,
    "credit": "parent_id reference_id source_id state date eligible amount".split()
    + TAX
    + CLASSIFICATION,
    "reversal": "parent_id reference_id source_id state date eligible amount".split()
    + TAX
    + CLASSIFICATION,
    "release": "parent_id source_id state date amount".split() + APPROVAL,
    "closure": "parent_id source_id state date amount".split() + APPROVAL,
    "payment": "parent_id source_id state date amount".split(),
    "payment_refund": "parent_id source_id state date amount".split(),
    "receipt": "parent_id source_id state date amount".split(),
    "receipt_refund": "parent_id source_id state date amount".split(),
    "expected_budget": ["parent_id"] + [f"expected_{name}" for name in BUDGET_MEASURES],
    "expected_grant": ["parent_id"] + EXPECTED,
}
PARENTS = {
    "allocation": "grant",
    "budget": "allocation",
    "commitment": "budget",
    "bill": "budget",
    "credit": "budget",
    "reversal": "budget",
    "release": "commitment",
    "closure": "commitment",
    "payment": "bill",
    "payment_refund": "payment",
    "receipt": "grant",
    "receipt_refund": "receipt",
    "expected_budget": "budget",
    "expected_grant": "grant",
}
SOURCES = {
    "grant": "ngo.grant",
    "allocation": "ngo.project.grant.allocation",
    "budget": "ngo.budget.line",
    "commitment": "purchase.order.line",
    "bill": "account.move.line",
    "credit": "account.move.line",
    "reversal": "account.move.line",
    "release": "ngo.release",
    "closure": "ngo.closure",
    "payment": "cash.settlement",
    "payment_refund": "cash.refund",
    "receipt": "donor.receipt",
    "receipt_refund": "donor.refund",
}
STATES = {
    "grant": {"active", "closed"},
    "allocation": {"approved"},
    "budget": {"approved"},
    "commitment": {"purchase", "cancel"},
    "bill": {"draft", "posted", "cancel"},
    "credit": {"draft", "posted", "cancel"},
    "reversal": {"draft", "posted", "cancel"},
    "release": {"approved"},
    "closure": {"released", "cancelled"},
    "payment": {"posted"},
    "payment_refund": {"posted"},
    "receipt": {"posted"},
    "receipt_refund": {"posted"},
}
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,99}\Z")
MONEY = re.compile(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,4})?\Z")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
ZERO = Decimal("0")


class ReconciliationError(ValueError):
    """Input does not satisfy the declared financial contract."""


def require(condition, message, line=None):
    if not condition:
        prefix = f"row {line}: " if line else ""
        raise ReconciliationError(prefix + message)


def parse_day(value, line):
    require(bool(ISO_DATE.fullmatch(value)), "invalid ISO date", line)
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ReconciliationError(f"row {line}: invalid calendar date") from exc


def parse_money(value, places, signed, line):
    require(bool(MONEY.fullmatch(value)), "invalid finite decimal amount", line)
    number = Decimal(value)
    require(signed or number >= ZERO, "negative source amount", line)
    require(len(value.partition(".")[2]) <= places, "excess currency precision", line)
    return number


@dataclass
class Row:
    line: int
    values: dict
    amounts: dict
    days: dict

    def __getitem__(self, name):
        return self.values[name]

    @property
    def kind(self):
        return self["record_type"]

    @property
    def cost(self):
        return self.amounts["amount"] + self.amounts.get("nonrecoverable_tax", ZERO)

    @property
    def gross(self):
        return self.cost + self.amounts.get("recoverable_tax", ZERO)


def read_rows(path):
    rows, ids, sources, metadata = [], set(), set(), None
    with Path(path).open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, strict=True)
        require(next(reader, None) == FIELDS, "missing or invalid exact CSV header")
        for values in reader:
            line = reader.line_num
            require(len(values) == len(FIELDS), "invalid column count or blank record", line)
            require(all(value == value.strip() for value in values), "surrounding whitespace", line)
            data = dict(zip(FIELDS, values, strict=True))
            kind = data["record_type"]
            require(kind in REQUIRED, "unknown record type", line)
            required = set(COMMON + REQUIRED[kind])
            allowed = required | ({"commitment_id"} if kind == "bill" else set())
            if kind in {"commitment", "bill", "credit", "reversal"}:
                allowed.add("tax_ref")
            require(all(data[name] for name in required), "missing required field", line)
            require(
                not any(data[name] for name in set(FIELDS) - allowed),
                "unused field populated",
                line,
            )
            require(data["places"] in {"0", "1", "2", "3", "4"}, "invalid currency places", line)
            require(
                bool(re.fullmatch(r"[A-Z]{3}", data["currency"])), "invalid currency code", line
            )
            require(data["mode"] == "current", "historical mode unsupported", line)
            require(data["as_of"] == data["extracted_on"], "historical cutoff unsupported", line)
            current = tuple(
                data[name]
                for name in ("company", "currency", "places", "as_of", "extracted_on", "mode")
            )
            require(
                metadata is None or metadata == current, "company/currency/snapshot mismatch", line
            )
            metadata = current
            for name in (
                "id",
                "company",
                "parent_id",
                "reference_id",
                "commitment_id",
                "source_id",
                "project",
                "category",
                "approval_ref",
                "approval_actor",
                "account_id",
                "eligibility_ref",
                "tax_ref",
            ):
                require(
                    not data[name] or bool(TOKEN.fullmatch(data[name])),
                    "invalid stable identifier",
                    line,
                )
            require(data["id"] not in ids, "duplicate record id", line)
            ids.add(data["id"])
            if kind in SOURCES:
                require(
                    data["source_id"].startswith(SOURCES[kind] + ":")
                    and bool(re.fullmatch(r"[1-9][0-9]*", data["source_id"].split(":", 1)[1])),
                    "wrong source namespace",
                    line,
                )
                require(
                    data["source_id"] not in sources,
                    "duplicate source; split attribution unsupported",
                    line,
                )
                sources.add(data["source_id"])
            if kind in STATES:
                require(data["state"] in STATES[kind], "ineligible or unknown state", line)
            if data["eligible"]:
                require(data["eligible"] in {"yes", "no"}, "invalid eligibility flag", line)
                types = {
                    "bill": {"in_invoice"},
                    "credit": {"in_refund"},
                    "reversal": {"in_refund", "entry"},
                }
                require(data["move_type"] in types[kind], "unsupported accounting move type", line)
                require(data["account_kind"] in {"expense", "other"}, "invalid account kind", line)
                require(
                    data["eligible"] == "no" or data["account_kind"] == "expense",
                    "eligible cost requires approved expense account",
                    line,
                )
            if data["approval_role"]:
                expected = "grant_approver" if kind == "grant" else "funding_approver"
                require(data["approval_role"] == expected, "wrong approval authority", line)
            days = {
                name: parse_day(data[name], line)
                for name in ("as_of", "extracted_on", "date", "approved_on", "start", "end")
                if data[name]
            }
            require(
                all(
                    day <= days["as_of"]
                    for name, day in days.items()
                    if name not in {"start", "end"}
                ),
                "future-dated fact or approval",
                line,
            )
            if "start" in days:
                require(days["start"] <= days["end"], "invalid eligibility window", line)
            if "date" in days and "approved_on" in days:
                require(
                    days["approved_on"] <= days["date"], "approval follows release/closure", line
                )
            amounts = {
                name: parse_money(
                    data[name],
                    int(data["places"]),
                    name in {"expected_actual", "expected_available"},
                    line,
                )
                for name in ["amount", *TAX, *EXPECTED]
                if data[name]
            }
            row = Row(line, data, amounts, days)
            if "nonrecoverable_tax" in amounts:
                require(
                    bool(data["tax_ref"]) == (amounts["nonrecoverable_tax"] > ZERO),
                    "nonrecoverable tax requires explicit source evidence",
                    line,
                )
            if "amount" in amounts:
                require(
                    row.gross >= ZERO
                    if kind == "budget"
                    else row.gross == ZERO
                    if kind == "closure"
                    else row.gross > ZERO,
                    "invalid zero source amount",
                    line,
                )
                if kind == "commitment":
                    require(row.cost > ZERO, "obligation needs eligible cost", line)
            rows.append(row)
    require(bool(rows), "empty worksheet")
    return rows


def related(by_id, row, field, kind):
    target = by_id.get(row[field])
    require(target is not None and target.kind == kind, "missing or wrong-type reference", row.line)
    return target


def validate_relationships(rows, by_id):
    pairs = set()
    for row in rows:
        if row.kind not in PARENTS:
            continue
        parent = related(by_id, row, "parent_id", PARENTS[row.kind])
        if row.kind.startswith("expected_"):
            continue
        effective = row.days.get("date", row.days.get("approved_on"))
        parent_day = parent.days.get("date", parent.days.get("approved_on"))
        require(effective >= parent_day, "child predates parent evidence", row.line)
        if "approved_on" in row.days:
            require(
                row.days["approved_on"] >= parent_day, "approval predates parent evidence", row.line
            )
        if row.kind in {"allocation", "budget"}:
            dimension = "project" if row.kind == "allocation" else "category"
            key = (row.kind, parent["id"], row[dimension])
            require(key not in pairs, "duplicate funding dimension", row.line)
            pairs.add(key)
        if row.kind == "allocation":
            require(
                parent.days["start"] <= row.days["start"] <= row.days["end"] <= parent.days["end"],
                "allocation outside grant window",
                row.line,
            )
        if row.kind in {"bill", "commitment"}:
            allocation = related(by_id, parent, "parent_id", "allocation")
            require(
                allocation.days["start"] <= effective <= allocation.days["end"],
                "cost outside allocation window",
                row.line,
            )
        if row.kind == "bill" and row["commitment_id"]:
            commitment = related(by_id, row, "commitment_id", "commitment")
            require(
                commitment["parent_id"] == row["parent_id"],
                "bill commitment budget mismatch",
                row.line,
            )
            require(effective >= commitment.days["date"], "bill predates obligation", row.line)
        if row.kind in {"credit", "reversal"}:
            original = related(by_id, row, "reference_id", "bill")
            require(original["state"] == "posted", "correction requires posted original", row.line)
            require(
                original["parent_id"] == row["parent_id"]
                and all(
                    original[name] == row[name]
                    for name in ("eligible", "account_id", "account_kind", "eligibility_ref")
                ),
                "correction attribution mismatch",
                row.line,
            )
            require(effective >= original.days["date"], "correction predates original", row.line)
            for name in ["amount", *TAX]:
                require(
                    row.amounts[name] <= original.amounts[name],
                    "correction exceeds original component",
                    row.line,
                )
                if row.kind == "reversal":
                    require(
                        row.amounts[name] == original.amounts[name],
                        "reversal must reverse full original",
                        row.line,
                    )
        if row.kind == "payment":
            require(parent["state"] == "posted", "cash settlement requires posted bill", row.line)


def calculate(rows, by_id):
    budgets = {
        row["id"]: dict.fromkeys(BUDGET_MEASURES, ZERO) for row in rows if row.kind == "budget"
    }
    grants = {row["id"]: dict.fromkeys(MEASURES, ZERO) for row in rows if row.kind == "grant"}
    require(bool(grants), "worksheet requires a grant")
    billed, releases = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    corrected = defaultdict(lambda: defaultdict(lambda: ZERO))
    settled, refunded, donor_refunded = (
        defaultdict(lambda: ZERO),
        defaultdict(lambda: ZERO),
        defaultdict(lambda: ZERO),
    )
    closures = {}
    cash_refunded = defaultdict(lambda: ZERO)
    allocations = defaultdict(lambda: ZERO)
    budgeted = defaultdict(lambda: ZERO)

    for row in rows:
        kind = row.kind
        if kind == "grant":
            grants[row["id"]]["award"] = row.cost
        elif kind == "allocation":
            allocations[row["parent_id"]] += row.cost
        elif kind == "budget":
            budgets[row["id"]]["budget"] = row.cost
            budgeted[row["parent_id"]] += row.cost
        elif kind == "bill" and row["state"] == "posted" and row["eligible"] == "yes":
            budgets[row["parent_id"]]["actual"] += row.cost
            if row["commitment_id"]:
                billed[row["commitment_id"]] += row.cost
        elif kind in {"credit", "reversal"} and row["state"] == "posted":
            original = by_id[row["reference_id"]]
            for name in ["amount", *TAX]:
                corrected[original["id"]][name] += row.amounts[name]
                require(
                    corrected[original["id"]][name] <= original.amounts[name],
                    "cumulative credits/reversals exceed original",
                    row.line,
                )
            if row["eligible"] == "yes":
                budgets[row["parent_id"]]["actual"] -= row.cost
                if original["commitment_id"]:
                    billed[original["commitment_id"]] -= row.cost
        elif kind == "release":
            releases[row["parent_id"]] += row.cost
            require(
                releases[row["parent_id"]] <= by_id[row["parent_id"]].cost,
                "partial releases exceed approved obligation",
                row.line,
            )
        elif kind == "closure":
            require(row["parent_id"] not in closures, "duplicate final closure", row.line)
            closures[row["parent_id"]] = row
        elif kind == "payment":
            original = by_id[row["parent_id"]]
            settled[original["id"]] += row.cost
            budgets[original["parent_id"]]["paid"] += row.cost
        elif kind == "payment_refund":
            payment = by_id[row["parent_id"]]
            refunded[payment["id"]] += row.cost
            require(
                refunded[payment["id"]] <= payment.cost, "cash refunds exceed settlement", row.line
            )
            original = by_id[payment["parent_id"]]
            cash_refunded[original["id"]] += row.cost
            budgets[original["parent_id"]]["paid"] -= row.cost
        elif kind == "receipt":
            grants[row["parent_id"]]["received"] += row.cost
        elif kind == "receipt_refund":
            receipt = by_id[row["parent_id"]]
            donor_refunded[receipt["id"]] += row.cost
            require(
                donor_refunded[receipt["id"]] <= receipt.cost,
                "donor refunds exceed receipt",
                row.line,
            )
            grants[receipt["parent_id"]]["received"] -= row.cost

    for row in rows:
        if row.kind == "bill":
            require(
                settled[row["id"]] - cash_refunded[row["id"]] <= row.gross,
                "net cash settlements exceed original gross bill",
                row.line,
            )
        elif row.kind == "release" and row["parent_id"] in closures:
            require(
                row.days["date"] <= closures[row["parent_id"]].days["date"],
                "partial release follows final closure",
                row.line,
            )
        elif row.kind == "grant":
            require(
                allocations[row["id"]] <= row.cost, "allocations exceed approved award", row.line
            )
            grants[row["id"]]["allocation"] = allocations[row["id"]]
        elif row.kind == "allocation":
            require(budgeted[row["id"]] <= row.cost, "budgets exceed approved allocation", row.line)
        elif row.kind == "commitment":
            closure = closures.get(row["id"])
            require(
                row["state"] != "cancel"
                or (closure is not None and closure["state"] == "cancelled"),
                "cancelled obligation requires approved cancellation closure",
                row.line,
            )
            require(
                closure is None or closure["state"] != "cancelled" or row["state"] == "cancel",
                "cancellation closure requires cancelled source",
                row.line,
            )
            net = billed[row["id"]]
            budgets[row["parent_id"]]["open"] += (
                ZERO if closure else max(ZERO, row.cost - net - releases[row["id"]])
            )
            budgets[row["parent_id"]]["overbilled"] += max(ZERO, net - row.cost)

    for budget_id, totals in budgets.items():
        totals["available"] = totals["budget"] - totals["actual"] - totals["open"]
        allocation = by_id[by_id[budget_id]["parent_id"]]
        for name in BUDGET_MEASURES:
            grants[allocation["parent_id"]][name] += totals[name]
    return {"budgets": budgets, "grants": grants}


def verify(path=DEFAULT_WORKSHEET):
    """Return Decimal totals only after every independent expected row reconciles."""
    with localcontext() as context:
        context.prec = 40
        rows = read_rows(path)
        by_id = {row["id"]: row for row in rows}
        validate_relationships(rows, by_id)
        result = calculate(rows, by_id)
        seen = set()
        for row in rows:
            if row.kind not in {"expected_budget", "expected_grant"}:
                continue
            group = "budgets" if row.kind == "expected_budget" else "grants"
            key = (group, row["parent_id"])
            require(key not in seen, "duplicate expected total", row.line)
            seen.add(key)
            for name, value in result[group][row["parent_id"]].items():
                require(
                    row.amounts[f"expected_{name}"] == value,
                    f"expected {name} does not reconcile",
                    row.line,
                )
        required = {(group, key) for group, totals in result.items() for key in totals}
        require(seen == required, "missing independent expected totals")
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worksheet", nargs="?", type=Path, default=DEFAULT_WORKSHEET)
    args = parser.parse_args(argv)
    try:
        result = verify(args.worksheet)
    except (ReconciliationError, OSError, UnicodeError, csv.Error) as exc:
        # File errors may carry sensitive paths; do not echo their arbitrary text.
        message = (
            str(exc) if isinstance(exc, ReconciliationError) else "cannot read valid UTF-8 CSV"
        )
        print(f"NGO16_INVALID: {message}", file=sys.stderr)
        return 1
    print(
        f"NGO16_OK: {len(result['grants'])} grant(s), {len(result['budgets'])} budget(s) reconciled"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
