"""Domain rule tests for expense validation."""

from datetime import date

from odoo.tests import TransactionCase

from ..domain.expense_rules import (
    validate_expense_amount,
    validate_expense_date,
    validate_expense_description,
)


class TestExpenseRules(TransactionCase):
    def test_amount_when_zero_negative_nan_inf_bool_or_missing_rejects(self):
        """Test that invalid amounts are rejected."""
        invalid_amounts = [0, -10, float("nan"), float("inf"), True, None, "not_a_number"]

        for amount in invalid_amounts:
            with self.assertRaises(ValueError):
                validate_expense_amount(amount)

    def test_amount_when_positive_number_accepts(self):
        """Test that positive amounts are accepted."""
        validate_expense_amount(50)
        validate_expense_amount(0.01)
        validate_expense_amount(100.50)

    def test_description_when_blank_or_non_text_rejects_and_valid_value_is_trimmed(self):
        for description in (" ", "\n\t", None, 12):
            with self.subTest(description=description), self.assertRaises(ValueError):
                validate_expense_description(description)

        self.assertEqual(validate_expense_description("  Receipt attached  "), "Receipt attached")

    def test_date_when_missing_incomplete_period_or_outside_rejects_and_bounds_accept(self):
        """Test date validation with various scenarios."""
        start = date(2026, 2, 1)
        end = date(2026, 11, 30)

        with self.assertRaises(ValueError):
            validate_expense_date(None, start, end)

        with self.assertRaises(ValueError):
            validate_expense_date(date(2026, 5, 15), None, end)

        with self.assertRaises(ValueError):
            validate_expense_date(date(2026, 5, 15), start, None)

        with self.assertRaises(ValueError):
            validate_expense_date(date(2026, 1, 15), start, end)

        with self.assertRaises(ValueError):
            validate_expense_date(date(2026, 12, 15), start, end)

        validate_expense_date(date(2026, 2, 1), start, end)
        validate_expense_date(date(2026, 11, 30), start, end)
        validate_expense_date(date(2026, 5, 15), start, end)
