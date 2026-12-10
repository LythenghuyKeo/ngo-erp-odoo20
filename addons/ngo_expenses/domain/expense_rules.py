"""Pure-Python expense validation rules (standard library only)."""

import math
from datetime import date


def validate_expense_amount(amount):
    """Reject bool, non-number, NaN, infinity, zero and negatives."""
    if isinstance(amount, bool):
        raise ValueError("Expense amount cannot be a boolean.")
    if amount is None:
        raise ValueError("Expense amount is required.")
    try:
        amount_float = float(amount)
    except (TypeError, ValueError):
        raise ValueError("Expense amount must be a number.")
    if math.isnan(amount_float):
        raise ValueError("Expense amount cannot be NaN.")
    if math.isinf(amount_float):
        raise ValueError("Expense amount cannot be infinite.")
    if amount_float <= 0:
        raise ValueError("Expense amount must be positive.")


def validate_expense_date(expense_date, start, end):
    """Reject missing date, incomplete period, and dates outside [start, end]."""
    if not expense_date:
        raise ValueError("Expense date is required.")
    if not isinstance(expense_date, date):
        raise ValueError("Expense date must be a date.")
    if not start or not end:
        raise ValueError("Expense period is incomplete (start and end dates required).")
    if not (start <= expense_date <= end):
        raise ValueError(f"Expense date must be between {start} and {end}.")
