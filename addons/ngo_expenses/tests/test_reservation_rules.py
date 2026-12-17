"""Domain rule tests for reservation release."""

from odoo.tests import TransactionCase

from ..domain.reservation_rules import BalanceChanged, ReleaseError, plan_release


class TestReservationRules(TransactionCase):
    def test_release_plan_when_amount_omitted_frees_whole_balance_as_final(self):
        self.assertEqual(plan_release(500, None, None, 0.01), (500, True))

    def test_release_plan_when_amount_below_balance_is_partial(self):
        self.assertEqual(plan_release(500, 200, 500, 0.01), (200, False))

    def test_release_plan_when_amount_equals_balance_is_final(self):
        self.assertEqual(plan_release(500, 500.001, 500, 0.01), (500, True))

    def test_release_plan_when_amount_exceeds_balance_rejects(self):
        with self.assertRaises(ReleaseError):
            plan_release(500, 500.02, None, 0.01)

    def test_release_plan_when_amount_is_invalid_rejects(self):
        for value in (0, -1, float("nan"), float("inf"), True, "5"):
            with self.assertRaises(ReleaseError):
                plan_release(500, value, None, 0.01)

    def test_release_plan_when_seen_balance_is_stale_rejects(self):
        with self.assertRaises(BalanceChanged):
            plan_release(300, 200, 500, 0.01)

    def test_release_plan_when_nothing_is_open_allows_closing_only(self):
        self.assertEqual(plan_release(0, None, 0, 0.01), (0, True))
        self.assertEqual(plan_release(0, 0, 0, 0.01), (0, True))
