"""Framework-independent grant business rules.

Odoo model adapters translate ValueError into Odoo ValidationError.
"""

from datetime import date
from math import isfinite


def validate_grant(amount: float, start_date: date | None, end_date: date | None) -> None:
    if not isfinite(amount) or amount <= 0:
        raise ValueError("Grant amount must be greater than zero")
    if start_date and end_date and end_date < start_date:
        raise ValueError("Grant end date cannot precede start date")


def validate_agreement(
    reference: str | None, start_date: date | None, end_date: date | None
) -> None:
    """Incomplete drafts and legacy awards are allowed; activation needs agreement terms."""
    if not reference or not reference.strip():
        raise ValueError("An agreement reference is required before activation")
    if not start_date or not end_date:
        raise ValueError("Agreement start and end dates are required before activation")


def next_grant_state(current: str, action: str) -> str:
    allowed = {
        ("draft", "submit"): "submitted",
        ("submitted", "approve"): "active",
        ("submitted", "return"): "draft",
        ("active", "close"): "closed",
    }
    try:
        return allowed[(current, action)]
    except KeyError as exc:
        raise ValueError(f"Cannot {action} a grant in state {current}") from exc
