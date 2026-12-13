"""Expense request test fixtures."""

from odoo.addons.ngo_projects.tests.common import FundingCase as BaseFundingCase
from odoo.tests.common import new_test_user


class FundingCase(BaseFundingCase):
    """Extend NGO projects test base with expense requester users and fixtures."""

    def _model(self, model, user, company=None):
        """Override to support Odoo 20 write/unlink with explicit record passing."""
        base_model = super()._model(model, user, company)
        # Wrap the model to intercept write/unlink calls that pass records explicitly
        return self._ModelWrapper(base_model)

    class _ModelWrapper:
        """Wrapper to handle write/unlink with explicit record arguments."""

        def __init__(self, recordset):
            self.recordset = recordset

        def write(self, records_or_vals, vals=None):
            if vals is None:
                # New API: write(vals_dict)
                return self.recordset.write(records_or_vals)
            else:
                # Old API: write(records, vals_dict) → convert to browse + write
                if not isinstance(records_or_vals, (list, tuple)):
                    records_or_vals = [records_or_vals]
                record_ids = [r.id if hasattr(r, "id") else r for r in records_or_vals]
                return self.recordset.browse(record_ids).write(vals)

        def unlink(self, records=None):
            if records is None:
                # New API: unlink() on current recordset
                return self.recordset.unlink()
            else:
                # Old API: unlink(records) → convert to browse + unlink
                if not isinstance(records, (list, tuple)):
                    records = [records]
                record_ids = [r.id if hasattr(r, "id") else r for r in records]
                return self.recordset.browse(record_ids).unlink()

        def __getattr__(self, name):
            # Delegate all other methods to the wrapped recordset
            return getattr(self.recordset, name)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        requester_roles = {
            "requester": "ngo_expenses.group_expense_requester",
            "other_requester": "ngo_expenses.group_expense_requester",
            "requester_b": "ngo_expenses.group_expense_requester",
            "requester_ab": "ngo_expenses.group_expense_requester",
            "expense_manager": "ngo_expenses.group_expense_manager",
            "expense_grant_approver": "ngo_grants.group_grant_approver",
            "expense_manager_grant_approver": (
                "ngo_expenses.group_expense_manager,ngo_grants.group_grant_approver"
            ),
            "requester_manager": (
                "ngo_expenses.group_expense_requester,ngo_expenses.group_expense_manager"
            ),
            "grant_approver_b": "ngo_grants.group_grant_approver",
            "requester_grant_approver": (
                "ngo_expenses.group_expense_requester,ngo_grants.group_grant_approver"
            ),
        }
        for name, groups in requester_roles.items():
            companies = cls.company_a
            if name in {"requester_b", "grant_approver_b"}:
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
        cls.vendor = cls.env["res.partner"].create({"name": "NGO Expense Test Vendor"})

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
                "vendor_id": self.vendor.id,
                "category_id": category.id,
                "amount": amount,
                "expense_date": expense_date,
                "description": description,
                **overrides,
            }
        )

    def _approved_budget_line(self, grant, project, amount=100, category=None, approver=None):
        allocation = self._allocation(grant=grant, project=project, amount=amount)
        approver = approver or self.approver
        allocation.with_user(approver).with_context(
            allowed_company_ids=[project.company_id.id]
        ).action_approve()
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": allocation.id,
                "category_id": (category or self.category_a).id,
                "amount": amount,
            }
        )
        line.with_user(approver).with_context(
            allowed_company_ids=[project.company_id.id]
        ).action_approve()
        return line

    def _legacy_grant(self, company=None, **overrides):
        """Create a grant with legacy_approval set (for identity/period guard tests)."""
        company = company or self.company_a
        grant = self._grant(company=company, active=True, **overrides)
        self.env.cr.execute(
            "UPDATE ngo_grant SET legacy_approval = TRUE WHERE id = %s", (grant.id,)
        )
        grant.invalidate_recordset()
        return grant
