"""Budget neutrality tests for expense requests."""

from .common import FundingCase


class TestExpenseBudgetNeutrality(FundingCase):
    def _budget_snapshot(self, grant, project=None, allocation=None):
        """Take a budget snapshot excluding ngo_funding_revision (lock token)."""
        self.env.invalidate_all()
        snapshot = {
            "grant": grant.read(["ngo_allocated_amount", "ngo_remaining_amount", "amount"])[0],
        }
        if project:
            snapshot["project"] = project.read(
                ["ngo_funded_amount", "ngo_remaining_amount", "ngo_budget_amount"]
            )[0]
        if allocation:
            snapshot["allocation"] = allocation.read(["amount", "state"])[0]
        snapshot["budget_line_count"] = self.env["ngo.budget.line"].search_count([])
        return snapshot

    def test_expense_when_created_edited_and_deleted_leaves_funding_unchanged(self):
        """Test that expense operations don't affect funding figures."""
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        baseline = self._budget_snapshot(grant, project, allocation)

        grant_only_expense = self._model(
            "ngo.expense.request", self.requester, self.company_a
        ).create(
            {
                "grant_id": grant.id,
                "category_id": self.category_a.id,
                "amount": grant.ngo_remaining_amount,
                "expense_date": "2026-05-15",
                "description": "Grant-only expense",
            }
        )

        after_create = self._budget_snapshot(grant, project, allocation)
        self.assertEqual(after_create["grant"], baseline["grant"])
        self.assertEqual(after_create["project"], baseline["project"])
        self.assertEqual(after_create["allocation"], baseline["allocation"])

        project_expense = self._model("ngo.expense.request", self.requester, self.company_a).create(
            {
                "grant_id": grant.id,
                "project_id": project.id,
                "category_id": self.category_a.id,
                "amount": allocation.ngo_remaining_amount,
                "expense_date": "2026-05-15",
                "description": "Project-linked expense",
            }
        )

        after_both = self._budget_snapshot(grant, project, allocation)
        self.assertEqual(after_both["grant"], baseline["grant"])
        self.assertEqual(after_both["project"], baseline["project"])
        self.assertEqual(after_both["allocation"], baseline["allocation"])

        grant_only_expense.write({"amount": grant.ngo_remaining_amount / 2})

        after_edit = self._budget_snapshot(grant, project, allocation)
        self.assertEqual(after_edit["grant"], baseline["grant"])
        self.assertEqual(after_edit["project"], baseline["project"])
        self.assertEqual(after_edit["allocation"], baseline["allocation"])

        grant_only_expense.unlink()

        after_delete_1 = self._budget_snapshot(grant, project, allocation)
        self.assertEqual(after_delete_1["grant"], baseline["grant"])
        self.assertEqual(after_delete_1["project"], baseline["project"])
        self.assertEqual(after_delete_1["allocation"], baseline["allocation"])

        project_expense.unlink()

        after_delete_all = self._budget_snapshot(grant, project, allocation)
        self.assertEqual(after_delete_all, baseline)
