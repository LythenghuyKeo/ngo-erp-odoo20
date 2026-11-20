"""Framework-independent registry and allocation invariants."""

import math


def normalize_code(value):
    return str(value or "").strip().upper()


def validate_amount(amount):
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("Allocation amount must be finite and greater than zero.")


def validate_dates(start, end, required=False):
    if required and (not start or not end):
        raise ValueError("Both dates are required.")
    if bool(start) != bool(end):
        raise ValueError("Provide both dates or leave both blank.")
    if start and end and end < start:
        raise ValueError("End date cannot precede start date.")


def validate_window(start, end, parent_start, parent_end):
    validate_dates(start, end, required=True)
    validate_dates(parent_start, parent_end, required=True)
    if start < parent_start or end > parent_end:
        raise ValueError("Allocation dates must fit within both project and grant periods.")
