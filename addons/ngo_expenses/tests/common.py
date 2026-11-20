"""Expense request test fixtures."""

from odoo.addons.ngo_projects.tests.common import FundingCase as BaseFundingCase
from odoo.tests.common import new_test_user


class FundingCase(BaseFundingCase):
    """Extend NGO projects test base with expense requester users and fixtures."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        requester_roles = {
            "requester": "ngo_expenses.group_expense_requester",
            "other_requester": "ngo_expenses.group_expense_requester",
            "requester_b": "ngo_expenses.group_expense_requester",
            "requester_ab": "ngo_expenses.group_expense_requester",
            "expense_manager": "ngo_expenses.group_expense_manager",
            "requester_grant_approver": (
                "ngo_expenses.group_expense_requester,ngo_grants.group_grant_approver"
            ),
        }
        for name, groups in requester_roles.items():
            companies = cls.company_a
            if name == "requester_b":
                companies = cls.company_b
            elif name == "requester_ab":
                companies = cls.company_a | cls.company_b
            elif name == "expense_manager":
                companies = cls.company_a
            setattr(
                cls,
                name,
                new_test_user(
                    cls.env,
                    login=f"ngo14_{name}",
                    groups=groups,
                    company_id=companies[0].id,
                    company_ids=[(6, 0, companies.ids)],
                ),
            )

        cls.category_a = cls.env["ngo.budget.category"].create(
            {
                "name": "Test Category A",
                "code": "TESTA",
                "description": "Test category for company A",
                "company_id": cls.company_a.id,
            }
        )
        cls.category_b = cls.env["ngo.budget.category"].create(
            {
                "name": "Test Category B",
                "code": "TESTB",
                "description": "Test category for company B",
                "company_id": cls.company_b.id,
            }
        )

    def _expense(
        self,
        grant=None,
        project=None,
        category=None,
        amount=50,
        expense_date="2026-05-15",
        description="Test expense",
        user=None,
        **overrides,
    ):
        """Create an expense request as a requester."""
        grant = grant or self._grant()
        category = category or self.category_a
        user = user or self.requester
        company = grant.company_id or self.company_a

        return self._model("ngo.expense.request", user, company).create(
            {
                "grant_id": grant.id,
                "project_id": project.id if project else False,
                "category_id": category.id,
                "amount": amount,
                "expense_date": expense_date,
                "description": description,
                **overrides,
            }
        )

    def _legacy_grant(self, company=None, **overrides):
        """Create a grant with legacy_approval set (for identity/period guard tests)."""
        company = company or self.company_a
        grant = self._grant(company=company, active=True, **overrides)
        self.env.cr.execute(
            "UPDATE ngo_grant SET legacy_approval = TRUE WHERE id = %s", (grant.id,)
        )
        grant.invalidate_recordset()
        return grant
