"""Permission tests for expense requests."""

from odoo.exceptions import AccessError

from .common import FundingCase


class TestExpensePermissions(FundingCase):
    def test_expense_when_requester_reads_foreign_request_directly_rejects(self):
        """Test that direct read of foreign request is denied."""
        expense = self._model("ngo.expense.request", self.requester, self.company_a).create(
            {
                "grant_id": self._grant().id,
                "category_id": self.category_a.id,
                "amount": 50,
                "expense_date": "2026-05-15",
                "description": "Test",
            }
        )

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.other_requester, self.company_a).browse(
                expense.id
            ).read()

    def test_expense_when_requester_searches_counts_or_groups_sees_only_own(self):
        """Test that searches, counts and groups exclude foreign requests."""
        expense1 = self._expense(user=self.requester)
        self._expense(user=self.other_requester)

        requester_view = self._model("ngo.expense.request", self.requester, self.company_a)

        self.assertEqual(requester_view.search_count([]), 1)
        self.assertEqual(requester_view.search([]).id, expense1.id)

        groups = requester_view.read_group([], ["id"], [])
        self.assertEqual(len(groups), 1)

    def test_expense_when_requester_batch_writes_or_deletes_mixed_ownership_rejects_all(self):
        """Test that batch writes/deletes on mixed ownership fail atomically."""
        expense1 = self._expense(user=self.requester)
        expense2 = self._expense(user=self.other_requester)

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester, self.company_a).write(
                [expense1, expense2], {"amount": 60}
            )

        self.assertEqual(expense1.amount, 50)

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester, self.company_a).unlink(
                [expense1, expense2]
            )

        self.assertTrue(self.env["ngo.expense.request"].browse(expense1.id))

    def test_expense_when_requester_also_grant_approver_still_sees_only_own(self):
        """Test that grant approver role does not widen expense visibility."""
        expense1 = self._expense(user=self.requester_grant_approver)
        self._model("ngo.expense.request", self.other_requester, self.company_a).create(
            {
                "grant_id": self._grant().id,
                "category_id": self.category_a.id,
                "amount": 50,
                "expense_date": "2026-05-15",
                "description": "Test",
            }
        )

        approver_view = self._model(
            "ngo.expense.request", self.requester_grant_approver, self.company_a
        )

        self.assertEqual(approver_view.search_count([]), 1)
        self.assertEqual(approver_view.search([]).id, expense1.id)

    def test_expense_when_manager_edits_or_deletes_foreign_drafts_succeeds(self):
        """Test that managers can edit and delete foreign drafts."""
        expense = self._expense(user=self.requester)

        self._model("ngo.expense.request", self.expense_manager, self.company_a).write(
            expense, {"amount": 75}
        )
        self.assertEqual(expense.amount, 75)

        self._model("ngo.expense.request", self.expense_manager, self.company_a).unlink(expense)
        self.assertFalse(self.env["ngo.expense.request"].browse(expense.id).exists())

    def test_expense_when_manager_changes_requester_rejects(self):
        """Test that manager cannot change the requester."""
        expense = self._expense(user=self.requester)

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.expense_manager, self.company_a).write(
                expense, {"requester_id": self.other_requester.id}
            )

    def test_expense_when_company_b_requester_or_manager_reads_company_a_rejects(self):
        """Test that company isolation works."""
        expense = self._expense(user=self.requester)

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester_b, self.company_b).browse(
                expense.id
            ).read()

    def test_expense_when_multi_company_requester_selects_only_a_hides_b(self):
        """Test that company selection restricts visibility."""
        self._expense(user=self.requester_ab)
        self._model("ngo.expense.request", self.requester_ab, self.company_b).create(
            {
                "grant_id": self._grant(company=self.company_b).id,
                "category_id": self.category_b.id,
                "amount": 50,
                "expense_date": "2026-05-15",
                "description": "Test",
            }
        )

        ab_view_a = self._model("ngo.expense.request", self.requester_ab, self.company_a)
        ab_view_b = self._model("ngo.expense.request", self.requester_ab, self.company_b)

        self.assertEqual(ab_view_a.search_count([]), 1)
        self.assertEqual(ab_view_b.search_count([]), 1)

    def test_expense_when_portal_or_plain_employee_has_no_access(self):
        """Test that portal and plain employee users have no access."""
        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.portal, self.company_a).create(
                {
                    "grant_id": self._grant().id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                }
            )

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.employee, self.company_a).create(
                {
                    "grant_id": self._grant().id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                }
            )

    def test_expense_when_requester_orphaned_manager_can_edit_and_delete(self):
        """Test that manager can still edit/delete when requester is deactivated."""
        expense = self._expense(user=self.requester)

        self.requester.active = False

        self._model("ngo.expense.request", self.expense_manager, self.company_a).write(
            expense, {"amount": 75}
        )
        self.assertEqual(expense.amount, 75)

        self._model("ngo.expense.request", self.expense_manager, self.company_a).unlink(expense)

    def test_expense_when_requester_reads_grant_project_and_allocation_succeeds(self):
        """Test that requester can read grants, projects and allocations (B6)."""
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        requester_view_grant = self._model("ngo.grant", self.requester, self.company_a)
        requester_view_project = self._model("project.project", self.requester, self.company_a)
        requester_view_allocation = self._model(
            "ngo.project.grant.allocation", self.requester, self.company_a
        )

        self.assertTrue(requester_view_grant.search([("id", "=", grant.id)]))
        self.assertTrue(requester_view_project.search([("id", "=", project.id)]))
        self.assertTrue(requester_view_allocation.search([("id", "=", allocation.id)]))
