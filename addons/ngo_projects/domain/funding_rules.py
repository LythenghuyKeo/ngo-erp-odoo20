"""Framework-independent donor funding schedule and receipt rules.

Standard library only. Odoo adapters translate ValueError into ValidationError.
"""

import math


def validate_funding_amount(amount):
    """Reject bool, non-number, NaN, infinity, zero and negatives."""
    if isinstance(amount, bool):
        raise ValueError("Funding amount cannot be a boolean.")
    if amount is None:
        raise ValueError("Funding amount is required.")
    try:
        amount_float = float(amount)
    except (TypeError, ValueError):
        raise ValueError("Funding amount must be a number.")
    if math.isnan(amount_float):
        raise ValueError("Funding amount cannot be NaN.")
    if math.isinf(amount_float):
        raise ValueError("Funding amount cannot be infinite.")
    if amount_float <= 0:
        raise ValueError("Funding amount must be positive.")


def normalize_reference(value):
    """Return the trimmed external reference, or False when blank.

    A blank reference is stored as False so it is exempt from the active-receipt
    uniqueness rule (manual entries without a bank reference stay allowed).
    """
    cleaned = (value or "").strip()
    return cleaned or False


def reference_key(value):
    """Return the case-insensitive uniqueness key for a reference, or None when blank.

    Blank references never collide; only trimmed, case-folded non-empty values do.
    """
    cleaned = (value or "").strip()
    return cleaned.casefold() if cleaned else None
