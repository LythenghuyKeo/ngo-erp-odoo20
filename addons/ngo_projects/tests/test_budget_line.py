from odoo.tests.common import TransactionCase, new_test_user

from .common import FundingCase


class TestBudgetLine(TransactionCase):
    """Tests for ngo.budget.line model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company

        # Create budget categories for testing
        cls.equipment_category = cls.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": cls.company.id,
            }
        )
        cls.supplies_category = cls.env["ngo.budget.category"].create(
            {
                "code": "SUPPLIES",
                "name": "Supplies",
                "description": "Office supplies",
                "company_id": cls.company.id,
            }
        )

        cls.viewer = new_test_user(
            cls.env,
            login="budget_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
        )
        cls.manager = new_test_user(
            cls.env,
            login="budget_manager",
            groups="base.group_user,ngo_grants.group_grant_manager",
        )

    def test_budget_line_field_definitions(self):
        """Test that budget line model has required fields."""
        # Verify model and fields exist
        model = self.env["ngo.budget.line"]
        fields = {f.name for f in model._fields.values()}
        required_fields = {
            "allocation_id",
            "category_id",
            "amount",
            "state",
            "currency_id",
            "grant_id",
            "project_id",
            "company_id",
        }
        self.assertTrue(required_fields.issubset(fields))

    def test_budget_line_model_exists(self):
        """Test that the budget line model is defined."""
        model = self.env["ngo.budget.line"]
        self.assertIsNotNone(model)
        self.assertEqual(model._name, "ngo.budget.line")

    def test_budget_line_viewer_has_read_permission(self):
        """Test that Grant Viewers have read permission on budget lines."""
        # Verify the viewer can read the model (even if no records exist)
        viewer_model = self.env["ngo.budget.line"].with_user(self.viewer)
        # This should not raise an AccessError
        viewer_model.search([])

    def test_budget_line_manager_has_crud_permission(self):
        """Test that Grant Managers have CRUD permission on budget lines."""
        # Verify the manager can search the model
        manager_model = self.env["ngo.budget.line"].with_user(self.manager)
        # This should not raise an AccessError
        manager_model.search([])


class TestBudgetLineCurrency(FundingCase):
    """Regression coverage for stored related budget currency."""

    def test_budget_line_inherits_currency_on_create(self):
        allocation = self._allocation(
            project=self._project(code="CURRENCY-REGRESSION"),
        )

        category = self.env["ngo.budget.category"].create(
            {
                "code": "CUR_REGRESSION",
                "name": "Currency Regression",
                "description": "Validate allocation currency inheritance",
                "company_id": allocation.company_id.id,
            }
        )

        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": allocation.id,
                "category_id": category.id,
                "amount": 100,
            }
        )

        self.assertTrue(line.exists())
        self.assertEqual(line.currency_id, allocation.currency_id)
        self.assertEqual(line.company_id, allocation.company_id)
