"""Framework-independent budget business rules.

Odoo model adapters translate ValueError into Odoo ValidationError.
"""

import re
from math import isfinite


def validate_budget_category_code(code: str | None) -> str:
    """Normalize and validate budget category code.

    Returns normalized code (uppercase, trimmed).
    Raises ValueError if code is invalid.
    """
    if not code:
        raise ValueError("Budget category code is required")

    normalized = code.strip().upper()
    if not re.match(r"^[A-Z][A-Z0-9_]{1,15}$", normalized):
        raise ValueError(
            "Budget category code must be 2–16 characters, start with a letter, "
            "and contain only uppercase letters, digits, and underscores"
        )
    return normalized


def validate_budget_category_name(name: str | None) -> str:
    """Normalize and validate budget category name.

    Returns normalized name (trimmed).
    Raises ValueError if name is invalid.
    """
    if not name:
        raise ValueError("Budget category name is required")

    normalized = name.strip()
    if not normalized:
        raise ValueError("Budget category name cannot be blank")
    return normalized


def validate_budget_category_description(description: str | None) -> str:
    """Normalize and validate budget category description.

    Returns normalized description (trimmed).
    Raises ValueError if description is invalid.
    """
    if not description:
        raise ValueError("Budget category description is required")

    normalized = description.strip()
    if not normalized:
        raise ValueError("Budget category description cannot be blank")
    return normalized


def validate_budget_line_amount(amount: float) -> None:
    """Validate budget line amount is non-negative and finite."""
    if not isfinite(amount) or amount < 0:
        raise ValueError("Budget line amount must be non-negative and finite")
