"""Framework-independent grant business rules.

Odoo model adapters translate ValueError into Odoo ValidationError.
"""

from datetime import date


def validate_grant(amount: float, start_date: date | None, end_date: date | None) -> None:
    if amount <= 0:
        raise ValueError("Grant amount must be greater than zero")
    if start_date and end_date and end_date < start_date:
        raise ValueError("Grant end date cannot precede start date")


def next_grant_state(current: str, action: str) -> str:
    allowed = {("draft", "activate"): "active", ("active", "close"): "closed"}
    try:
        return allowed[(current, action)]
    except KeyError as exc:
        raise ValueError(f"Cannot {action} a grant in state {current}") from exc
