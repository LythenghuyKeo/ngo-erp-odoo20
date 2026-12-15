"""Framework-independent budget adjustment rules.

Odoo model adapters translate ValueError into Odoo ValidationError.
"""

import math

KINDS = ("increase", "decrease", "transfer")


def validate_adjustment_deltas(kind, deltas):
    """Check the signed per-line changes of one adjustment.

    Deltas must already be rounded to the currency precision.
    """
    if kind not in KINDS:
        raise ValueError("Adjustment kind must be increase, decrease or transfer.")
    if not deltas:
        raise ValueError("Add at least one budget line to the adjustment.")
    if any(not math.isfinite(delta) or delta == 0 for delta in deltas):
        raise ValueError("Each adjustment row must change the amount by a finite, non-zero value.")
    if kind == "increase" and not (len(deltas) == 1 and deltas[0] > 0):
        raise ValueError("An increase has exactly one row with a positive amount.")
    if kind == "decrease" and not (len(deltas) == 1 and deltas[0] < 0):
        raise ValueError("A decrease has exactly one row with a negative amount.")
    if kind == "transfer" and (
        len(deltas) < 2
        or round(sum(deltas), 6) != 0
        or all(delta > 0 for delta in deltas)
        or all(delta < 0 for delta in deltas)
    ):
        raise ValueError("A transfer must move money between lines and net to zero.")


def validate_reason(reason):
    """Return the trimmed reason or raise if it is blank."""
    normalized = (reason or "").strip()
    if not normalized:
        raise ValueError("A reason is required.")
    return normalized


def validate_effective_date(effective_date, window_start, window_end):
    if not effective_date:
        raise ValueError("An effective date is required.")
    if effective_date < window_start or effective_date > window_end:
        raise ValueError("The effective date must fall inside the allocation period.")


def reduction_floor(amount, available):
    """Lowest amount a line may be reduced to: its actual plus open exposure."""
    return amount - available
