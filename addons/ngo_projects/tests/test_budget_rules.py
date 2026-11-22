"""Pure budget transition policy regressions."""

from odoo.tests.common import TransactionCase

from ..domain.budget_rules import next_budget_state, validate_budget_line_amount


class TestBudgetRules(TransactionCase):
    def test_transitions_when_valid_return_expected_state(self):
        for state, action, expected in [
            ("draft", "approve", "approved"),
            ("approved", "close", "closed"),
            ("closed", "reopen", "approved"),
            ("approved", "return", "draft"),
            ("approved", "cancel", "cancelled"),
            ("cancelled", "return", "draft"),
        ]:
            self.assertEqual(next_budget_state(state, action), expected)

    def test_legacy_when_unreviewed_only_review_or_withdraw_allowed(self):
        self.assertEqual(next_budget_state("closed", "return", True), "draft")
        self.assertEqual(next_budget_state("closed", "review", True), "closed")
        with self.assertRaises(ValueError):
            next_budget_state("closed", "reopen", True)
        with self.assertRaises(ValueError):
            next_budget_state("draft", "close")

    def test_amount_when_invalid_rejects_nonfinite_and_negative(self):
        validate_budget_line_amount(0)
        for value in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                validate_budget_line_amount(value)
