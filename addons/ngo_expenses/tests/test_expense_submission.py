"""Submission workflow, authorization and budget neutrality regressions."""

from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestExpenseSubmission(FundingCase):
    def _budget_snapshot(self, grant, project, allocation):
        self.env.invalidate_all()
        return (
            grant.with_user(self.manager).read(
                ["amount", "ngo_allocated_amount", "ngo_remaining_amount"]
            ),
            project.read(["ngo_budget_amount", "ngo_funded_amount", "ngo_remaining_amount"]),
            allocation.read(["amount", "state", "ngo_budgeted_amount", "ngo_unbudgeted_amount"]),
            self.env["ngo.budget.line"].search_count([]),
        )

    def test_submission_when_valid_grant_only_succeeds(self):
        expense = self._expense()
        self.assertTrue(expense.action_submit())
        self.assertEqual(expense.state, "submitted")
        with self.assertRaises((UserError, AccessError)):
            expense.action_submit()
        with self.assertRaises((UserError, AccessError)):
            expense.write({"amount": 60})
        with self.assertRaises((UserError, AccessError)):
            expense.unlink()

    def test_submission_when_project_linked_leaves_funding_unchanged(self):
        grant, project = self._grant(), self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project, amount=9999)
        baseline = self._budget_snapshot(grant, project, allocation)
        expense.action_submit()
        self.assertEqual(expense.state, "submitted")
        self.assertEqual(self._budget_snapshot(grant, project, allocation), baseline)
        with self.assertRaises(UserError):
            self._as_approver(allocation).action_cancel()

    def test_submission_when_foreign_or_unprivileged_rejects(self):
        expense = self._expense()
        for user in (self.other_requester, self.expense_manager, self.employee, self.portal):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                expense.with_user(user).action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_company_not_selected_rejects(self):
        expense = self._expense(user=self.requester_ab)
        with self.assertRaises(AccessError):
            expense.with_context(allowed_company_ids=[self.company_b.id]).action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_invalid_batch_keeps_all_drafts(self):
        first = self._expense()
        second = self._expense(description="   ")
        with self.assertRaises(ValidationError):
            (first | second).action_submit()
        self.assertEqual((first | second).mapped("state"), ["draft", "draft"])

    def test_submission_when_category_archived_rejects(self):
        expense = self._expense()
        self.category_a.with_user(self.grant_manager).active = False
        with self.assertRaises(ValidationError):
            expense.action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_project_archived_rejects(self):
        grant, project = self._grant(), self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project)
        project.active = False
        with self.assertRaises(ValidationError):
            expense.action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_grant_closed_rejects(self):
        expense = self._expense()
        # Simulate an externally invalidated legacy parent; ordinary closure is guarded.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE ngo_grant SET state = 'closed' WHERE id = %s", [expense.grant_id.id]
        )
        expense.grant_id.invalidate_recordset()
        with self.assertRaises(ValidationError):
            expense.action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_direct_state_write_or_create_rejects(self):
        expense = self._expense()
        with self.assertRaises(UserError):
            expense.with_context(expense_submission=True).write({"state": "submitted"})
        with self.assertRaises(UserError):
            self._expense(state="submitted")
        self.assertEqual(expense.state, "draft")

    def test_submission_when_valid_batch_submits_all(self):
        first, second = self._expense(), self._expense()
        (first | second).action_submit()
        self.assertEqual((first | second).mapped("state"), ["submitted", "submitted"])

    def test_submission_when_submitted_grant_close_rejects(self):
        expense = self._expense()
        expense.action_submit()
        with self.assertRaises(UserError):
            expense.grant_id.with_user(self.grant_manager).action_close()

    def test_submission_when_context_supplies_state_still_creates_draft(self):
        expense = self._expense()
        copied = expense.with_context(default_state="submitted").copy()
        self.assertEqual(copied.state, "draft")

    def test_submission_when_batch_has_foreign_request_keeps_all_drafts(self):
        own = self._expense(user=self.expense_manager)
        foreign = self._expense()
        batch = own | foreign.with_user(self.expense_manager)
        with self.assertRaises(AccessError):
            batch.action_submit()
        self.assertEqual(own.state, "draft")
        self.assertEqual(foreign.state, "draft")

    def test_submission_when_allocation_invalidated_rejects(self):
        grant, project = self._grant(), self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project)
        # Simulate legacy corruption which ordinary allocation decisions prohibit.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE ngo_project_grant_allocation SET state = 'cancelled' WHERE id = %s",
            [allocation.id],
        )
        allocation.invalidate_recordset()
        with self.assertRaises(ValidationError):
            expense.action_submit()
        self.assertEqual(expense.state, "draft")

    def test_submission_when_date_outside_allocation_rejects(self):
        grant, project = self._grant(), self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project)
        # Model writes validate dates already; submission must recheck imported legacy data.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE ngo_expense_request SET expense_date = '2026-01-15' WHERE id = %s",
            [expense.id],
        )
        expense.invalidate_recordset()
        with self.assertRaises(ValidationError):
            expense.action_submit()
        self.assertEqual(expense.state, "draft")
