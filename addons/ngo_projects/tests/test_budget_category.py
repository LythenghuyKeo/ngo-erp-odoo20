from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user


class TestBudgetCategory(TransactionCase):
    """Tests for ngo.budget.category model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create(
            {"name": "Other Company", "currency_id": cls.company.currency_id.id}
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
        cls.no_access = new_test_user(
            cls.env,
            login="no_budget_access",
            groups="base.group_user",
        )

    def test_budget_category_creation_with_valid_code(self):
        """Test creating a budget category with a valid code."""
        category = self.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment purchases",
                "company_id": self.company.id,
            }
        )
        self.assertEqual(category.code, "EQUIPMENT")
        self.assertEqual(category.name, "Equipment")
        self.assertTrue(category.active)

    def test_budget_category_code_normalization(self):
        """Test that code is normalized to uppercase."""
        category = self.env["ngo.budget.category"].create(
            {
                "code": "  equipment  ",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": self.company.id,
            }
        )
        self.assertEqual(category.code, "EQUIPMENT")

    def test_budget_category_code_invalid_format_rejected(self):
        """Test that invalid code formats are rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.category"].create(
                {
                    "code": "123INVALID",  # starts with digit
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_code_too_long_rejected(self):
        """Test that code longer than 16 characters is rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.category"].create(
                {
                    "code": "VERY_LONG_CODE_NAME_TOO_LONG",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_blank_name_rejected(self):
        """Test that blank name is rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.category"].create(
                {
                    "code": "EQUIPMENT",
                    "name": "   ",  # whitespace only
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_blank_description_rejected(self):
        """Test that blank description is rejected."""
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.category"].create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_code_uniqueness_per_company(self):
        """Test that code is unique within a company."""
        self.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": self.company.id,
            }
        )
        with self.assertRaises(ValidationError):
            self.env["ngo.budget.category"].create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment Items",
                    "description": "Equipment purchases",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_code_can_differ_across_companies(self):
        """Test that the same code can exist in different companies."""
        cat1 = self.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": self.company.id,
            }
        )
        cat2 = self.env["ngo.budget.category"].create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": self.other_company.id,
            }
        )
        self.assertNotEqual(cat1.company_id.id, cat2.company_id.id)

    def test_budget_category_code_cannot_be_changed(self):
        """Test that code is immutable after creation."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        with self.assertRaises(UserError):
            category.write({"code": "ASSETS"})

    def test_budget_category_company_cannot_be_changed(self):
        """Test that company is immutable after creation."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        with self.assertRaises(UserError):
            category.write({"company_id": self.other_company.id})

    def test_budget_category_name_description_editable(self):
        """Test that name and description are editable."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        category.write(
            {
                "name": "Capital Equipment",
                "description": "Major equipment purchases",
            }
        )
        self.assertEqual(category.name, "Capital Equipment")
        self.assertEqual(category.description, "Major equipment purchases")

    def test_budget_category_cannot_be_deleted(self):
        """Test that budget categories cannot be hard-deleted."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        with self.assertRaises(UserError):
            category.unlink()

    def test_budget_category_cannot_be_copied(self):
        """Test that budget categories cannot be duplicated."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        with self.assertRaises(UserError):
            category.copy()

    def test_budget_category_archive_requires_manager(self):
        """Test that only Grant Managers can archive categories."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )

        # Manager can archive
        category.with_user(self.manager).action_archive()
        self.assertFalse(category.active)

        # Viewer cannot restore
        with self.assertRaises(AccessError):
            category.with_user(self.viewer).action_unarchive()

    def test_budget_category_unarchive_requires_manager(self):
        """Test that only Grant Managers can restore archived categories."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                    "active": False,
                }
            )
        )

        # Manager can restore
        category.with_user(self.manager).action_unarchive()
        self.assertTrue(category.active)

    def test_budget_category_viewer_can_read(self):
        """Test that Grant Viewers can read budget categories."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        viewer_category = self.env["ngo.budget.category"].with_user(self.viewer).browse(category.id)
        self.assertEqual(viewer_category.name, "Equipment")

    def test_budget_category_viewer_cannot_create(self):
        """Test that Grant Viewers cannot create budget categories."""
        with self.assertRaises(AccessError):
            self.env["ngo.budget.category"].with_user(self.viewer).create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )

    def test_budget_category_no_access_user_cannot_read(self):
        """Test that users without grant groups cannot read budget categories."""
        category = (
            self.env["ngo.budget.category"]
            .with_user(self.manager)
            .create(
                {
                    "code": "EQUIPMENT",
                    "name": "Equipment",
                    "description": "Capital equipment",
                    "company_id": self.company.id,
                }
            )
        )
        with self.assertRaises(AccessError):
            self.env["ngo.budget.category"].with_user(self.no_access).browse(category.id).name

    def test_budget_category_manager_can_create_edit_archive(self):
        """Test that Grant Managers have full access to budget categories."""
        manager_categories = self.env["ngo.budget.category"].with_user(self.manager)

        # Create
        category = manager_categories.create(
            {
                "code": "EQUIPMENT",
                "name": "Equipment",
                "description": "Capital equipment",
                "company_id": self.company.id,
            }
        )

        # Edit
        category.write({"name": "Capital Equipment"})
        self.assertEqual(category.name, "Capital Equipment")

        # Archive
        category.action_archive()
        self.assertFalse(category.active)
