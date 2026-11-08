"""Framework-free business policies exercised by the Odoo test runner."""

from datetime import date

from odoo.tests.common import TransactionCase

from ..domain.project_rules import normalize_code, validate_amount, validate_dates, validate_window


class TestProjectRules(TransactionCase):
    def test_code_when_padded_or_lowercase_normalizes_identity(self):
        self.assertEqual(normalize_code("  ngo-11 / alpha  "), "NGO-11 / ALPHA")
        self.assertFalse(normalize_code("  "))
        self.assertFalse(normalize_code(None))

    def test_amount_when_nonpositive_or_nonfinite_rejects_funding(self):
        for amount in (0, -1, float("nan"), float("inf"), float("-inf")):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                validate_amount(amount)
        validate_amount(0.01)

    def test_dates_when_missing_reversed_or_same_day_enforce_requested_completeness(self):
        first, last = date(2026, 1, 1), date(2026, 12, 31)
        validate_dates(None, None)
        validate_dates(first, first, required=True)
        validate_dates(first, last, required=True)
        for start, end in ((first, None), (None, last), (last, first)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                validate_dates(start, end)
        with self.assertRaises(ValueError):
            validate_dates(None, None, required=True)

    def test_window_when_outside_or_missing_parent_period_rejects_association(self):
        first, middle, last = date(2026, 1, 1), date(2026, 6, 1), date(2026, 12, 31)
        validate_window(first, last, first, last)
        validate_window(middle, middle, first, last)
        for values in (
            (first, last, middle, last),
            (first, last, first, middle),
            (first, last, None, last),
            (first, last, first, None),
            (None, last, first, last),
            (last, first, first, last),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_window(*values)
