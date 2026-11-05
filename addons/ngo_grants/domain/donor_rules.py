"""Framework-independent donor business rules.

Odoo model adapters translate ValueError into Odoo ValidationError.
"""

DONOR_STATUS_ACTIVE = "active"
DONOR_STATUS_INACTIVE = "inactive"


def check_donor_eligibility(is_donor: bool, donor_status: str | None, archived: bool) -> None:
    """Raise ValueError unless the contact may be newly assigned to a grant."""
    if not is_donor:
        raise ValueError("The selected contact is not registered as a donor")
    if archived:
        raise ValueError("Archived donors cannot be assigned to grants")
    if donor_status != DONOR_STATUS_ACTIVE:
        raise ValueError("Inactive donors cannot be assigned to grants")


def duplicate_match_pattern(value: str | None) -> str | None:
    """Return a literal, case-insensitive `=ilike` pattern for duplicate matching.

    Surrounding whitespace is ignored and LIKE wildcards are escaped, so only an exact
    (case-insensitive) value matches. Blank values return None and never match.
    """
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    return cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def duplicate_match_key(value: str | None) -> str | None:
    """Return the case-insensitive comparison key matching `duplicate_match_pattern`."""
    cleaned = (value or "").strip()
    return cleaned.casefold() if cleaned else None
