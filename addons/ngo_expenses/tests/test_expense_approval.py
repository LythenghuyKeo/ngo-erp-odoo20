"""Expense approval workflow and history tests."""

from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestExpenseApproval(FundingCase):
    def _pending_final_approval(self, amount=50, manager=None, manager_reason=None):
        grant = self._grant(agreement_reference="NGO25-APPROVAL")
        project = self._project(code="NGO25-APPROVAL")
        self._approved_budget_line(grant, project)
        expense = self._expense(grant=grant, project=project, amount=amount)
        expense.with_user(self.requester).action_submit()
        expense.with_user(manager or self.expense_manager).action_approve(manager_reason)
        return expense

    def test_expense_when_vendor_missing_at_submission_rejects(self):
        expense = self._expense(vendor_id=False)

        with self.assertRaisesRegex(ValidationError, "vendor"):
            expense.with_user(self.requester).action_submit()

        self.assertEqual(expense.state, "draft")
        self.assertFalse(expense.approval_event_ids)

    def test_expense_when_both_stages_approve_records_history_and_pending_reservation(self):
        expense = self._pending_final_approval(manager_reason="Manager review complete")
        expense.with_user(self.expense_grant_approver).action_approve()

        self.assertEqual(expense.state, "approved_pending_reservation")
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", expense.id)]
        )
        self.assertEqual(len(reservation), 1)
        self.assertEqual(reservation.amount, expense.amount)
        self.assertEqual(reservation.reserved_by, self.expense_grant_approver)
        self.assertEqual(
            expense.approval_event_ids.mapped("outcome"),
            ["submitted", "approved", "approved"],
        )
        self.assertEqual(
            expense.approval_event_ids.mapped("stage"),
            ["requester", "expense_manager", "grant_approver"],
        )
        self.assertEqual(
            expense.approval_event_ids.mapped("actor_id").ids,
            [
                self.requester.id,
                self.expense_manager.id,
                self.expense_grant_approver.id,
            ],
        )
        self.assertEqual(expense.approval_event_ids[1].reason, "Manager review complete")
        self.assertTrue(all(event.decided_on for event in expense.approval_event_ids))

    def test_expense_when_requester_or_wrong_stage_role_decides_denies(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()
        revision = expense.grant_id.ngo_funding_revision

        with self.assertRaises(AccessError):
            expense.with_user(self.requester).action_approve()
        expense.grant_id.invalidate_recordset(["ngo_funding_revision"])
        self.assertEqual(expense.grant_id.ngo_funding_revision, revision)
        with self.assertRaises(AccessError):
            expense.with_user(self.expense_grant_approver).action_approve()

        expense.with_user(self.expense_manager).action_approve()
        with self.assertRaises(AccessError):
            expense.with_user(self.expense_manager).action_approve()

        self.assertEqual(expense.state, "pending_grant_approver")
        self.assertEqual(len(expense.approval_event_ids), 2)

    def test_expense_when_same_user_approves_both_stages_denies(self):
        for action in ("action_approve", "action_reject", "action_return"):
            expense = self._expense()
            expense.with_user(self.requester).action_submit()
            expense.with_user(self.expense_manager_grant_approver).action_approve()

            with self.subTest(action=action), self.assertRaises(AccessError):
                getattr(expense.with_user(self.expense_manager_grant_approver), action)()

            self.assertEqual(expense.state, "pending_grant_approver")
            self.assertEqual(len(expense.approval_event_ids), 2)

    def test_expense_when_returned_request_is_resubmitted_uses_current_manager(self):
        expense = self._pending_final_approval(
            manager=self.expense_manager_grant_approver,
        )
        expense.with_user(self.requester_grant_approver).action_return("Please amend the estimate")

        self.assertEqual(expense.state, "draft")
        self.assertEqual(expense.approval_event_ids[-1].outcome, "returned")
        self.assertEqual(
            expense.approval_event_ids[-1].reason,
            "Please amend the estimate",
        )

        expense.with_user(self.requester).write({"amount": 55})
        expense.with_user(self.requester).action_submit()
        expense.with_user(self.expense_manager).action_approve()
        expense.with_user(self.expense_manager_grant_approver).action_approve()

        self.assertEqual(expense.state, "approved_pending_reservation")
        self.assertEqual(len(expense.approval_event_ids), 6)
        self.assertEqual(
            expense.approval_event_ids[-1].actor_id, self.expense_manager_grant_approver
        )
        self.assertEqual(
            self.env["ngo.funding.reservation"].search_count(
                [("expense_request_id", "=", expense.id)]
            ),
            1,
        )

    def test_expense_when_final_approval_has_no_project_rejects_without_partial_decision(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()
        expense.with_user(self.expense_manager).action_approve()

        with self.assertRaisesRegex(ValidationError, "project"):
            expense.with_user(self.expense_grant_approver).action_approve()

        self.assertEqual(expense.state, "pending_grant_approver")
        self.assertEqual(len(expense.approval_event_ids), 2)
        self.assertFalse(
            self.env["ngo.funding.reservation"].search([("expense_request_id", "=", expense.id)])
        )

    def test_expense_when_rejection_or_return_lacks_reason_rejects(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()

        with self.assertRaises(ValidationError):
            expense.with_user(self.expense_manager).action_reject()
        with self.assertRaises(ValidationError):
            expense.with_user(self.expense_manager).action_return()
        self.assertEqual(expense.state, "pending_manager")
        self.assertEqual(len(expense.approval_event_ids), 1)

        expense.with_user(self.expense_manager).action_reject("Insufficient documentation")
        self.assertEqual(expense.state, "rejected")
        self.assertEqual(expense.approval_event_ids[-1].reason, "Insufficient documentation")

        with self.assertRaises(UserError):
            expense.with_user(self.requester).action_submit()
        with self.assertRaises(UserError):
            expense.with_user(self.requester).write({"description": "Reopen"})

    def test_expense_when_returned_request_has_history_manager_cannot_delete_it(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()
        expense.with_user(self.expense_manager).action_return("Please amend")

        with self.assertRaises(UserError):
            expense.with_user(self.expense_manager).unlink()

        self.assertEqual(expense.state, "draft")
        self.assertEqual(expense.approval_event_ids[-1].outcome, "returned")

    def test_expense_when_foreign_company_grant_approver_reads_request_denies(self):
        expense = self._expense()

        with self.assertRaises(AccessError):
            expense.with_user(self.grant_approver_b).read()

    def test_expense_approval_history_when_requester_reads_own_but_cannot_mutate(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()
        event = expense.approval_event_ids[0]

        self.assertEqual(event.with_user(self.requester).actor_id, self.requester)
        with self.assertRaises(AccessError):
            event.with_user(self.requester).write({"reason": "Spoofed"})
        with self.assertRaises(AccessError):
            self.env["ngo.expense.approval.event"].with_user(self.requester).create(
                {
                    "request_id": expense.id,
                    "stage": "expense_manager",
                    "outcome": "approved",
                    "actor_id": self.requester.id,
                    "decided_on": "2026-05-15 12:00:00",
                }
            )

    def test_expense_when_workflow_state_or_history_is_injected_rejects(self):
        expense = self._expense()

        for state in (
            "pending_manager",
            "pending_grant_approver",
            "approved_pending_reservation",
            "reservation_released",
        ):
            with self.subTest(state=state), self.assertRaises(UserError):
                expense.write({"state": state})

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": expense.grant_id.id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Injected history",
                    "approval_event_ids": [(0, 0, {})],
                }
            )
