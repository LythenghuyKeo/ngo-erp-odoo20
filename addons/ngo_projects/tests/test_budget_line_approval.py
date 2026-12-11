from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestBudgetLineApproval(FundingCase):
    def _line(self, allocation, code="BUDGET", amount=60):
        category = self.env["ngo.budget.category"].create(
            {
                "code": code,
                "name": code,
                "description": "Budget approval test",
                "company_id": allocation.company_id.id,
            }
        )
        return self.env["ngo.budget.line"].create(
            {"allocation_id": allocation.id, "category_id": category.id, "amount": amount}
        )

    def test_budget_line_when_funding_approver_acts_records_evidence(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        line = self._line(allocation)

        self._as_approver(line).action_approve()

        self.assertEqual(line.state, "approved")
        self.assertEqual(line.approved_by, self.approver)
        self.assertTrue(line.approved_on)
        with self.assertRaises(UserError):
            self._as_approver(line).write({"amount": 10})

    def test_budget_line_when_manager_calls_approve_denies_access(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        line = self._line(allocation)

        with self.assertRaises(AccessError):
            line.with_user(self.manager).action_approve()
        self.assertEqual(line.state, "draft")

    def test_budget_line_when_actor_injects_state_denies_access(self):
        allocation = self._allocation()
        line = self._line(allocation)

        with self.assertRaises(AccessError):
            self._as_approver(line).write({"state": "approved"})
        with self.assertRaises(AccessError):
            self.env["ngo.budget.line"].create(
                {
                    "allocation_id": allocation.id,
                    "category_id": line.category_id.id,
                    "amount": 50,
                    "state": "approved",
                }
            )
        self.assertFalse(line.approved_by)

    def test_budget_line_when_allocation_is_draft_rejects_approval(self):
        line = self._line(self._allocation())

        with self.assertRaises(UserError):
            self._as_approver(line).action_approve()
        self.assertEqual(line.state, "draft")

    def test_budget_line_when_wrong_company_denies_read(self):
        line = self._line(self._allocation())
        other_lines = self._model("ngo.budget.line", self.manager_b)

        self.assertFalse(other_lines.search([("id", "=", line.id)]))
        with self.assertRaises(AccessError):
            other_lines.browse(line.id).read(["amount"])

    def test_budget_line_when_total_exceeds_allocation_rejects_change(self):
        allocation = self._allocation()
        self._line(allocation)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._line(allocation, code="OVER", amount=41)

        remaining = self._line(allocation, code="REST", amount=40)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            remaining.write({"amount": 41})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            allocation.write({"amount": 99})
        self.assertEqual(remaining.amount, 40)
        self.assertEqual(allocation.amount, 100)
