"""Atomic expense funding reservation tests."""

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user

from .common import FundingCase


class TestFundingReservation(FundingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.expense_manager_b = new_test_user(
            cls.env,
            login="ngo25_expense_manager_b",
            groups="ngo_expenses.group_expense_manager",
            company_id=cls.company_b.id,
            company_ids=[(6, 0, [cls.company_b.id])],
        )
        cls.funding_approver_b = new_test_user(
            cls.env,
            login="ngo25_funding_approver_b",
            groups="ngo_projects.group_funding_approver",
            company_id=cls.company_b.id,
            company_ids=[(6, 0, [cls.company_b.id])],
        )

    def _pending_request(self, amount=60, budget=100, company=None):
        company = company or self.company_a
        grant = self._grant(
            amount=budget,
            company=company,
            agreement_reference=f"NGO25-RESERVATION-{company.id}",
        )
        project = self._project(
            code=f"NGO25-RESERVATION-{company.id}",
            budget=budget,
            company=company,
        )
        category = self.category_a if company == self.company_a else self.category_b
        funding_approver = self.approver if company == self.company_a else self.funding_approver_b
        line = self._approved_budget_line(
            grant,
            project,
            amount=budget,
            category=category,
            approver=funding_approver,
        )
        requester = self.requester if company == self.company_a else self.requester_b
        expense = self._expense(
            grant=grant,
            project=project,
            category=category,
            amount=amount,
            user=requester,
        )
        expense.with_user(requester).action_submit()
        manager = self.expense_manager if company == self.company_a else self.expense_manager_b
        expense.with_user(manager).action_approve()
        return expense, line

    def test_reservation_when_final_approval_reserves_budget_and_reduces_availability(self):
        expense, line = self._pending_request()

        expense.with_user(self.expense_grant_approver).action_approve()

        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )
        self.assertEqual(len(reservation), 1)
        self.assertEqual(reservation.budget_line_id, line)
        self.assertEqual(reservation.amount, 60)
        self.assertEqual(reservation.state, "reserved")
        self.assertEqual(reservation.reserved_by, self.expense_grant_approver)
        self.assertTrue(reservation.reserved_on)

        availability = self._model("ngo.budget.availability", self.viewer).get_availability(
            line_ids=[line.id]
        )
        self.assertEqual(availability["lines"][line.id]["open"], 60)
        self.assertEqual(availability["lines"][line.id]["available"], 40)

    def test_reservation_when_budget_is_insufficient_leaves_approval_unmodified(self):
        expense, line = self._pending_request(amount=101, budget=100)

        with self.assertRaisesRegex(ValidationError, "available budget"):
            expense.with_user(self.expense_grant_approver).action_approve()

        self.assertEqual(expense.state, "pending_grant_approver")
        self.assertEqual(len(expense.approval_event_ids), 2)
        self.assertFalse(
            self.env["ngo.funding.reservation"].search([("expense_request_id", "=", expense.id)])
        )
        availability = self._model("ngo.budget.availability", self.viewer).get_availability(
            line_ids=[line.id]
        )
        self.assertEqual(availability["lines"][line.id]["available"], 100)

    def test_reservation_when_batch_exceeds_capacity_creates_no_partial_rows(self):
        first, line = self._pending_request(amount=60, budget=100)
        second = self._expense(
            grant=first.grant_id,
            project=first.project_id,
            category=first.category_id,
            amount=60,
            user=self.other_requester,
        )
        second.with_user(self.other_requester).action_submit()
        second.with_user(self.expense_manager).action_approve()

        with self.assertRaisesRegex(ValidationError, "available budget"):
            (first | second).with_user(self.expense_grant_approver).action_approve()

        request_ids = (first.id, second.id)
        self.env.invalidate_all()
        requests = self.env["ngo.expense.request"].browse(request_ids)
        self.assertEqual(requests.mapped("state"), ["pending_grant_approver"] * 2)
        self.assertEqual(len(requests.mapped("approval_event_ids")), 4)
        self.assertFalse(
            self.env["ngo.funding.reservation"].search([("expense_request_id", "in", request_ids)])
        )
        availability = self._model("ngo.budget.availability", self.viewer).get_availability(
            line_ids=[line.id]
        )
        self.assertEqual(availability["lines"][line.id]["available"], 100)

    def test_reservation_when_request_is_retried_returns_existing_record(self):
        expense, _line = self._pending_request()
        approver = self.expense_grant_approver
        expense.with_user(approver).action_approve()
        reservation_model = self.env["ngo.funding.reservation"].with_user(approver)

        result = reservation_model._reserve_for_requests(expense.with_user(approver))

        self.assertTrue(result)
        self.assertEqual(
            self.env["ngo.funding.reservation"].search_count(
                [("expense_request_id", "=", expense.id)]
            ),
            1,
        )

    def test_reservation_when_final_approval_repeats_rejects_without_second_reservation(self):
        expense, _line = self._pending_request()
        expense.with_user(self.expense_grant_approver).action_approve()

        with self.assertRaises((AccessError, UserError)):
            expense.with_user(self.expense_grant_approver).action_approve()

        self.assertEqual(expense.state, "approved_pending_reservation")
        self.assertEqual(
            self.env["ngo.funding.reservation"].search_count(
                [("expense_request_id", "=", expense.id)]
            ),
            1,
        )

    def test_reservation_when_direct_creation_is_attempted_is_denied(self):
        expense, line = self._pending_request()

        with self.assertRaises(AccessError):
            self.env["ngo.funding.reservation"].with_user(self.expense_grant_approver).create(
                {
                    "expense_request_id": expense.id,
                    "budget_line_id": line.id,
                    "amount": expense.amount,
                    "reserved_by": self.expense_grant_approver.id,
                    "reserved_on": "2026-05-15 12:00:00",
                }
            )

    def test_reservation_when_release_has_wrong_role_or_reason_is_rejected(self):
        expense, _line = self._pending_request()
        expense.with_user(self.expense_grant_approver).action_approve()
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )

        with self.assertRaises(AccessError):
            reservation.with_user(self.employee).action_release("Cancel reservation")
        with self.assertRaises(AccessError):
            reservation.with_user(self.approver).write({"state": "released"})
        with self.assertRaises(ValidationError):
            reservation.with_user(self.approver).action_release(" ")

        self.assertEqual(reservation.state, "reserved")

    def test_reservation_when_funding_approver_releases_records_reason_and_actor(self):
        expense, line = self._pending_request()
        expense.with_user(self.expense_grant_approver).action_approve()
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )

        reservation.with_user(self.approver).action_release("Request withdrawn")

        self.assertEqual(reservation.state, "released")
        self.assertEqual(expense.state, "reservation_released")
        self.assertEqual(reservation.released_by, self.approver)
        self.assertTrue(reservation.released_on)
        self.assertEqual(reservation.release_reason, "Request withdrawn")
        availability = self._model("ngo.budget.availability", self.viewer).get_availability(
            line_ids=[line.id]
        )
        self.assertEqual(availability["lines"][line.id]["available"], 100)
        with self.assertRaises(UserError):
            reservation.with_user(self.approver).action_release("Try again")

    def test_reservation_when_foreign_company_funding_approver_releases_is_denied(self):
        expense, _line = self._pending_request()
        expense.with_user(self.expense_grant_approver).action_approve()
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )

        with self.assertRaises(AccessError):
            reservation.with_user(self.funding_approver_b).with_context(
                allowed_company_ids=[self.company_b.id]
            ).action_release("Cross-company attempt")

        self.assertEqual(reservation.state, "reserved")

    def _reserved(self, amount=60):
        expense, line = self._pending_request(amount=amount)
        expense.with_user(self.expense_grant_approver).action_approve()
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )
        return expense, line, reservation

    def _available(self, line):
        result = self._model("ngo.budget.availability", self.viewer).get_availability(
            line_ids=[line.id]
        )
        return result["lines"][line.id]["available"]

    def test_release_when_partial_frees_amount_and_keeps_reservation_active(self):
        expense, line, reservation = self._reserved()
        self.assertEqual(self._available(line), 40)

        reservation.with_user(self.approver).action_release(
            "Scope reduced", amount=20, expected_open_amount=60
        )

        self.assertEqual(reservation.state, "reserved")
        self.assertEqual(expense.state, "approved_pending_reservation")
        self.assertEqual(reservation.released_amount, 20)
        self.assertEqual(reservation.open_amount, 40)
        self.assertEqual(self._available(line), 60)
        release = reservation.release_ids
        self.assertEqual(
            (release.amount, release.balance_before, release.is_final), (20, 60, False)
        )
        self.assertEqual(release.released_by, self.approver)

    def test_release_when_remainder_is_released_after_partial_finishes_reservation(self):
        expense, line, reservation = self._reserved()
        decision = reservation.with_user(self.approver)
        decision.action_release("Scope reduced", amount=20)

        decision.action_release("Request withdrawn")

        self.assertEqual(reservation.state, "released")
        self.assertEqual(expense.state, "reservation_released")
        self.assertEqual(reservation.released_amount, 60)
        self.assertEqual(reservation.open_amount, 0)
        self.assertEqual(self._available(line), 100)
        self.assertEqual(reservation.release_ids.mapped("amount"), [20, 40])
        self.assertEqual(reservation.release_ids.mapped("is_final"), [False, True])

    def test_release_when_amount_exceeds_open_balance_is_rejected_unchanged(self):
        _expense, line, reservation = self._reserved()
        decision = reservation.with_user(self.approver)

        for amount in (60.01, 0, -5, float("nan"), float("inf")):
            with self.assertRaises(ValidationError):
                decision.action_release("Too much", amount=amount)

        self.assertEqual(reservation.state, "reserved")
        self.assertFalse(reservation.release_ids)
        self.assertEqual(self._available(line), 40)

    def test_release_when_seen_balance_is_stale_rejects_the_second_call(self):
        _expense, line, reservation = self._reserved()
        decision = reservation.with_user(self.approver)
        decision.action_release("Scope reduced", amount=20, expected_open_amount=60)

        with self.assertRaises(UserError):
            decision.action_release("Double click", amount=20, expected_open_amount=60)

        self.assertEqual(reservation.released_amount, 20)
        self.assertEqual(len(reservation.release_ids), 1)
        self.assertEqual(self._available(line), 60)

    def test_release_when_called_again_after_full_release_changes_nothing(self):
        _expense, line, reservation = self._reserved()
        decision = reservation.with_user(self.approver)
        decision.action_release("Request withdrawn")

        for kwargs in ({}, {"amount": 10}):
            with self.assertRaises(UserError):
                decision.action_release("Again", **kwargs)

        self.assertEqual(len(reservation.release_ids), 1)
        self.assertEqual(self._available(line), 100)

    def test_release_when_user_lacks_funding_approver_role_is_denied(self):
        _expense, _line, reservation = self._reserved()

        for user in (self.employee, self.expense_manager, self.requester):
            with self.assertRaises(AccessError):
                reservation.with_user(user).action_release("Not mine", amount=10)

        self.assertFalse(reservation.release_ids)

    def test_release_when_history_is_edited_or_deleted_is_rejected(self):
        _expense, _line, reservation = self._reserved()
        reservation.with_user(self.approver).action_release("Scope reduced", amount=20)
        release = reservation.release_ids

        with self.assertRaises(UserError):
            release.with_user(self.approver).write({"amount": 1})
        with self.assertRaises(UserError):
            release.sudo().write({"amount": 1})
        with self.assertRaises(UserError):
            release.sudo().unlink()
        with self.assertRaises(AccessError):
            self.env["ngo.funding.reservation.release"].with_user(self.approver).create(
                {"reservation_id": reservation.id, "amount": 5}
            )
