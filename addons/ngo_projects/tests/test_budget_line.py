from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user


class TestBudgetLine(TransactionCase):
    """Tests for ngo.budget.line model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create(
            {"name": "Other Company", "currency_id": cls.company.currency_id.id}
        )

        # Create a donor and grant
        cls.donor = cls.env["res.partner"].create(
            {
                "name": "Test Donor",
                "is_donor": True,
            }
        )
        cls.grant = cls.env["ngo.grant"].create(
            {
                "name": "Test Grant",
                "donor_id": cls.donor.id,
                "amount": 100000.0,
                "currency_id": cls.company.currency_id.id,
                "company_id": cls.company.id,
            }
        )
        # Note: Grant activation requires approval which isn't tested here.
        # For budget line tests, a draft grant is sufficient.

        # Create a project and allocation
        cls.project = cls.env["project.project"].create(
            {
                "name": "Test Project",
                "company_id": cls.company.id,
            }
        )
        cls.allocation = cls.env["ngo.project.grant.allocation"].create(
            {
                "grant_id": cls.grant.id,
                "project_id": cls.project.id,
                "amount": 50000.0,
                "currency_id": cls.company.currency_id.id,
                "company_id": cls.company.id,
            }
        )

        # Create budget categories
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

        # Create category for other company
        cls.other_company_category = cls.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Equipment for other company",
                "company_id": cls.other_company.id,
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

    def test_budget_line_creation_with_valid_data(self):
        """Test creating a budget line with valid data."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        self.assertEqual(line.amount, 25000.0)
        self.assertEqual(line.state, "draft")
        self.assertEqual(line.grant_id.id, self.grant.id)
        self.assertEqual(line.project_id.id, self.project.id)
        self.assertEqual(line.company_id.id, self.company.id)
        self.assertEqual(line.currency_id.id, self.company.currency_id.id)

    def test_budget_line_amount_zero_allowed(self):
        """Test that zero amount is allowed."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 0.0,
            }
        )
        self.assertEqual(line.amount, 0.0)

    def test_budget_line_negative_amount_rejected(self):
        """Test that negative amount is rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.line"].create(
                {
                    "allocation_id": self.allocation.id,
                    "category_id": self.equipment_category.id,
                    "amount": -1000.0,
                }
            )

    def test_budget_line_category_different_company_rejected(self):
        """Test that category from different company is rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.line"].create(
                {
                    "allocation_id": self.allocation.id,
                    "category_id": self.other_company_category.id,
                    "amount": 25000.0,
                }
            )

    def test_budget_line_unique_per_allocation_category(self):
        """Test that only one budget line per allocation-category pair is allowed."""
        self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.line"].create(
                {
                    "allocation_id": self.allocation.id,
                    "category_id": self.equipment_category.id,
                    "amount": 15000.0,
                }
            )

    def test_budget_line_multiple_categories_same_allocation(self):
        """Test that multiple categories can be used with the same allocation."""
        line1 = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        line2 = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.supplies_category.id,
                "amount": 15000.0,
            }
        )
        self.assertEqual(line1.allocation_id.id, line2.allocation_id.id)
        self.assertNotEqual(line1.category_id.id, line2.category_id.id)

    def test_budget_line_allocation_cannot_be_changed(self):
        """Test that allocation is immutable after creation."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )

        # Create another allocation
        project2 = self.env["project.project"].create(
            {
                "name": "Test Project 2",
                "company_id": self.company.id,
            }
        )
        allocation2 = self.env["ngo.project.grant.allocation"].create(
            {
                "grant_id": self.grant.id,
                "project_id": project2.id,
                "amount": 25000.0,
                "currency_id": self.company.currency_id.id,
                "company_id": self.company.id,
            }
        )

        with self.assertRaises(UserError):
            line.write({"allocation_id": allocation2.id})

    def test_budget_line_category_cannot_be_changed(self):
        """Test that category is immutable after creation."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )

        with self.assertRaises(UserError):
            line.write({"category_id": self.supplies_category.id})

    def test_budget_line_amount_editable(self):
        """Test that amount is editable."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        line.write({"amount": 30000.0})
        self.assertEqual(line.amount, 30000.0)

    def test_budget_line_state_editable(self):
        """Test that state is editable."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        line.write({"state": "approved"})
        self.assertEqual(line.state, "approved")

    def test_budget_line_related_fields_readonly(self):
        """Test that related fields are computed and read-only."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        self.assertEqual(line.grant_id.id, self.grant.id)
        self.assertEqual(line.project_id.id, self.project.id)
        self.assertEqual(line.company_id.id, self.company.id)
        self.assertEqual(line.currency_id.id, self.company.currency_id.id)

    def test_budget_line_viewer_can_read(self):
        """Test that Grant Viewers can read budget lines."""
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        viewer_line = self.env["ngo.budget.line"].with_user(self.viewer).browse(line.id)
        self.assertEqual(viewer_line.amount, 25000.0)

    def test_budget_line_viewer_cannot_create(self):
        """Test that Grant Viewers cannot create budget lines."""
        with self.assertRaises(AccessError):
            self.env["ngo.budget.line"].with_user(self.viewer).create(
                {
                    "allocation_id": self.allocation.id,
                    "category_id": self.equipment_category.id,
                    "amount": 25000.0,
                }
            )

    def test_budget_line_manager_can_create_edit(self):
        """Test that Grant Managers can create and edit budget lines."""
        manager_lines = self.env["ngo.budget.line"].with_user(self.manager)

        line = manager_lines.create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )

        line.write({"amount": 30000.0})
        self.assertEqual(line.amount, 30000.0)

    def test_budget_line_company_isolation_via_allocation(self):
        """Test that budget lines respect company isolation through allocation."""
        # Verify that the allocation enforces company
        self.assertEqual(self.allocation.company_id.id, self.company.id)

        # Create a budget line and verify company
        line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            }
        )
        self.assertEqual(line.company_id.id, self.company.id)

    def test_budget_line_multi_record_creation(self):
        """Test creating multiple budget lines in one operation."""
        lines_data = [
            {
                "allocation_id": self.allocation.id,
                "category_id": self.equipment_category.id,
                "amount": 25000.0,
            },
            {
                "allocation_id": self.allocation.id,
                "category_id": self.supplies_category.id,
                "amount": 15000.0,
            },
        ]
        lines = self.env["ngo.budget.line"].create(lines_data)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].amount, 25000.0)
        self.assertEqual(lines[1].amount, 15000.0)
