"""Pure-Python rules for releasing part or all of a funding reservation."""

import math


class ReleaseError(ValueError):
    """The requested release is not valid for the reservation balance."""


class BalanceChanged(ReleaseError):
    """The balance the approver saw is no longer the current balance."""


def _same(left, right, rounding):
    return abs(left - right) < rounding / 2


def _finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ReleaseError(f"{label} must be a finite number.")
    return value


def plan_release(open_amount, requested, expected, rounding):
    """Return ``(amount, is_final)`` for a release against the open balance.

    ``requested`` is ``None`` to free the whole open balance. ``expected`` is the balance the
    approver saw; a different current balance means someone else acted first.
    """
    if expected is not None:
        _finite_number(expected, "The expected balance")
        if not _same(expected, open_amount, rounding):
            raise BalanceChanged("The balance changed since it was shown.")
    if requested is None:
        return open_amount, True
    _finite_number(requested, "The release amount")
    if requested < 0 or (requested > open_amount and not _same(requested, open_amount, rounding)):
        raise ReleaseError("The release amount exceeds the remaining reserved balance.")
    if _same(requested, open_amount, rounding):
        return open_amount, True
    if requested <= 0:
        raise ReleaseError("A partial release must be positive.")
    return requested, False
