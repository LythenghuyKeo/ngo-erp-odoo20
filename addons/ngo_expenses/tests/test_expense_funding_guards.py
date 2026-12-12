"""Funding guard tests for expense requests."""

from odoo.exceptions import UserError

from .common import FundingCase


class TestExpenseFundingGuards(FundingCase):
    def test_grant_close_when_draft_exists_rejects_and_after_delete_succeeds(self):
        """Test that grant close is blocked while drafts exist."""
        grant = self._grant()
        self._expense(grant=grant)

        with self.assertRaisesRegex(UserError, "expense requests"):
            grant.action_close()

        expenses = self.env["ngo.expense.request"].search([("grant_id", "=", grant.id)])
        expenses.unlink()

        grant.action_close()
        self.assertEqual(grant.state, "closed")

    def test_grant_close_when_expense_awaits_approval_rejects(self):
        grant = self._grant()
        expense = self._expense(grant=grant)
        expense.with_user(self.requester).action_submit()

        with self.assertRaisesRegex(UserError, "unresolved expense requests"):
            grant.action_close()

        expense.with_user(self.expense_manager).action_reject("No longer needed")
        grant.action_close()
        self.assertEqual(grant.state, "closed")

    def test_allocation_cancel_or_return_when_linked_draft_exists_rejects(self):
        """Test that allocation cancel/return is blocked when linked drafts exist."""
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        self._expense(grant=grant, project=project)
        self._as_approver(allocation).write({"decision_reason": "Test decision"})

        with self.assertRaises(UserError):
            self._as_approver(allocation).action_cancel()

        with self.assertRaises(UserError):
            self._as_approver(allocation).action_return_to_draft()

        self.assertEqual(allocation.state, "approved")

    def test_allocation_cancel_when_only_grant_only_drafts_exist_succeeds(self):
        """Test that allocation cancel succeeds when only grant-only drafts exist."""
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        self._expense(grant=grant, project=False)

        self._as_approver(allocation).write({"decision_reason": "Funding no longer needed"})
        self._as_approver(allocation).action_cancel()
        self.assertEqual(allocation.state, "cancelled")

    def test_allocation_cancel_when_linked_expense_awaits_approval_rejects(self):
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project)
        expense.with_user(self.requester).action_submit()

        with self.assertRaisesRegex(UserError, "unresolved expense requests"):
            self._as_approver(allocation).action_cancel()

        self.assertEqual(allocation.state, "approved")

    def test_grant_company_or_currency_change_when_draft_exists_rejects(self):
        """Test that grant identity changes are blocked when drafts exist."""
        grant = self._legacy_grant()
        self._expense(grant=grant)

        with self.assertRaises(UserError):
            self._model("ngo.grant", self.grant_manager, self.company_a).write(
                grant, {"company_id": self.company_b.id}
            )

        with self.assertRaises(UserError):
            self._model("ngo.grant", self.grant_manager, self.company_a).write(
                grant, {"currency_id": self.company_b.currency_id.id}
            )

    def test_grant_period_change_when_grant_only_draft_falls_outside_rejects_and_inside_succeeds(
        self,
    ):
        """Test that grant period changes are blocked if drafts would fall outside."""
        grant = self._legacy_grant()

        with self.assertRaises(UserError):
            self._expense(grant=grant, expense_date="2025-12-31")

        with self.assertRaises(UserError):
            self._expense(grant=grant, expense_date="2027-01-01")

        self._expense(grant=grant, expense_date="2026-05-15")

        with self.assertRaises(UserError):
            self._model("ngo.grant", self.grant_manager, self.company_a).write(
                grant, {"start_date": "2026-06-01"}
            )

        with self.assertRaises(UserError):
            self._model("ngo.grant", self.grant_manager, self.company_a).write(
                grant, {"end_date": "2026-05-14"}
            )

        self._model("ngo.grant", self.grant_manager, self.company_a).write(
            grant, {"start_date": "2026-01-01", "end_date": "2026-12-31"}
        )
        self.assertTrue(grant)

    def test_guard_when_requester_cannot_read_blocking_draft_still_blocks(self):
        """Test that guards work even if requester cannot read the draft."""
        grant = self._grant()
        self._model("ngo.expense.request", self.requester, self.company_a).create(
            {
                "grant_id": grant.id,
                "category_id": self.category_a.id,
                "amount": 50,
                "expense_date": "2026-05-15",
                "description": "Test",
            }
        )

        with self.assertRaises(UserError):
            self._model("ngo.grant", self.grant_manager, self.company_a).write(
                grant, {"start_date": "2026-06-01"}
            )

    def test_grant_period_when_cleared_with_hidden_draft_rejects_without_details(self):
        grant = self._legacy_grant()
        self._expense(grant=grant, user=self.other_requester)
        for field_name in ("start_date", "end_date"):
            with self.assertRaises(UserError) as error:
                grant.write({field_name: False})
            self.assertNotIn("2026-05-15", str(error.exception))

    def test_grant_period_when_batch_updated_validates_each_grant(self):
        first = self._legacy_grant()
        second = self._legacy_grant()
        self._expense(grant=first)
        self._expense(grant=second)
        (first | second).write({"start_date": "2026-02-01"})
        self.assertEqual(first.start_date, second.start_date)
