"""Expense request model tests."""

from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestExpenseRequest(FundingCase):
    def test_expense_when_grant_only_draft_created_derives_company_currency(self):
        """Test that grant-only expense is created and derives company/currency."""
        expense = self._expense()
        self.assertEqual(expense.state, "draft")
        self.assertEqual(expense.company_id, self.company_a)
        self.assertEqual(expense.currency_id, self.company_a.currency_id)
        self.assertFalse(expense.project_id)

    def test_expense_when_project_with_approved_allocation_created_succeeds(self):
        """Test that project-linked expense is created when allocation is approved."""
        grant = self._grant()
        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        expense = self._expense(grant=grant, project=project)
        self.assertEqual(expense.state, "draft")
        self.assertEqual(expense.project_id, project)

    def test_expense_when_project_without_approved_allocation_rejects(self):
        """Test that project-linked expense is rejected without approved allocation."""
        grant = self._grant()
        project = self._project()

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, project=project)

        allocation = self._allocation(grant=grant, project=project)
        with self.assertRaises(ValidationError):
            self._expense(grant=grant, project=project)

        self._as_approver(allocation).action_approve()
        expense = self._expense(grant=grant, project=project)
        self.assertTrue(expense)

    def test_expense_when_grant_draft_submitted_or_closed_rejects(self):
        """Test that expenses cannot be created on non-active grants."""
        grant = self._model("ngo.grant", self.grant_manager, self.company_a).create(
            {
                "name": "Draft Grant",
                "donor_id": self.donor.id,
                "amount": 1000,
                "company_id": self.company_a.id,
                "currency_id": self.company_a.currency_id.id,
                "agreement_reference": "TEST-DRAFT",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )

        with self.assertRaises(ValidationError):
            self._expense(grant=grant)

        grant.action_submit()
        with self.assertRaises(ValidationError):
            self._expense(grant=grant)

        grant.action_approve()
        expense = self._expense(grant=grant)
        self.assertTrue(expense)

    def test_expense_when_grant_has_no_company_or_incomplete_period_rejects(self):
        """Test validation of grant company and period."""
        grant = self._legacy_grant()
        # Reproduce an unassigned historical grant, which normal writes cannot create.
        self.env.flush_all()
        self.env.cr.execute("UPDATE ngo_grant SET company_id = NULL WHERE id = %s", (grant.id,))
        grant.invalidate_recordset()
        # The company access boundary rejects this before link validation runs.
        with self.assertRaises(AccessError):
            self._expense(grant=grant)

        grant.write({"company_id": self.company_a.id, "start_date": False, "end_date": False})
        with self.assertRaises(ValidationError):
            self._expense(grant=grant)

    def test_expense_when_requester_edits_own_draft_fields_succeeds(self):
        """Test that requester can edit draft fields."""
        expense = self._expense()
        new_category = self.category_a

        expense.write(
            {
                "category_id": new_category.id,
                "amount": 75,
                "description": "Updated description",
            }
        )

        self.assertEqual(expense.category_id, new_category)
        self.assertEqual(expense.amount, 75)
        self.assertEqual(expense.description, "Updated description")

    def test_expense_when_vendor_changed_after_submission_rejects(self):
        expense = self._expense()
        expense.with_user(self.requester).action_submit()
        replacement = self.env["res.partner"].create({"name": "Different Vendor"})

        with self.assertRaises(UserError):
            expense.with_user(self.requester).write({"vendor_id": replacement.id})

        self.assertEqual(expense.vendor_id, self.vendor)

    def test_expense_when_vendor_company_differs_from_grant_rejects(self):
        vendor = self.env["res.partner"].create(
            {"name": "Company B Vendor", "company_id": self.company_b.id}
        )

        with self.assertRaises(ValidationError):
            self._expense(vendor_id=vendor.id)

    def test_expense_when_description_is_blank_rejects_and_valid_update_is_trimmed(self):
        expense = self._expense()

        with self.assertRaises(ValidationError):
            expense.write({"description": "   "})
        expense.write({"description": "  Updated description  "})
        self.assertEqual(expense.description, "Updated description")

        with self.assertRaises(ValidationError):
            self._expense(description="  ")

    def test_expense_when_grant_project_or_derived_field_changed_rejects(self):
        """Test that immutable fields cannot be changed."""
        expense = self._expense()
        new_grant = self._grant(amount=500)
        project = self._project()

        with self.assertRaises(UserError):
            expense.write({"grant_id": new_grant.id})

        with self.assertRaises(UserError):
            expense.write({"project_id": project.id})

        with self.assertRaises(UserError):
            expense.write({"company_id": self.company_b.id})

        with self.assertRaises(UserError):
            expense.write({"state": "submitted"})

    def test_expense_when_derived_fields_or_spoofed_requester_passed_on_create_rejects(self):
        """Test that derived fields and spoofed requester are rejected on create."""
        grant = self._grant()

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                    "company_id": self.company_a.id,
                }
            )

        with self.assertRaises(AccessError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                    "requester_id": self.other_requester.id,
                }
            )

    def test_expense_when_state_set_on_create_or_written_rejects(self):
        """Test that state cannot be set on create or changed on write."""
        with self.assertRaises(UserError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": self._grant().id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                    "state": "submitted",
                }
            )

        expense = self._expense()
        with self.assertRaises(UserError):
            expense.write({"state": "submitted"})

    def test_expense_when_category_other_company_or_archived_rejects(self):
        """Test category company matching and archive status."""
        grant = self._grant(company=self.company_a)

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, category=self.category_b)

        self.category_a.with_user(self.grant_manager).write({"active": False})
        with self.assertRaises(ValidationError):
            self._expense(grant=grant, category=self.category_a)

    def test_expense_when_category_archived_existing_draft_stays_editable(self):
        """Test that archived categories stay on existing drafts."""
        expense = self._expense(category=self.category_a)
        self.category_a.with_user(self.grant_manager).write({"active": False})

        expense.write({"amount": 60})
        self.assertEqual(expense.amount, 60)

        with self.assertRaises(ValidationError):
            self._expense(category=self.category_a)

    def test_expense_when_amount_invalid_or_below_precision_rejects_create_and_write(self):
        """Test amount validation."""
        grant = self._grant()

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, amount=0)

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, amount=-10)

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, amount=float("nan"))

        expense = self._expense(grant=grant, amount=50)

        with self.assertRaises(ValidationError):
            expense.write({"amount": 0})

    def test_expense_when_date_outside_grant_or_allocation_window_rejects_and_bounds_accept(self):
        """Test date validation against grant and allocation periods."""
        grant = self._grant()

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, expense_date="2025-12-31")

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, expense_date="2027-01-01")

        expense = self._expense(grant=grant, expense_date="2026-01-01")
        self.assertTrue(expense)

        project = self._project()
        allocation = self._allocation(grant=grant, project=project)
        self._as_approver(allocation).action_approve()

        with self.assertRaises(ValidationError):
            self._expense(grant=grant, project=project, expense_date="2026-01-15")

        expense = self._expense(grant=grant, project=project, expense_date="2026-02-01")
        self.assertTrue(expense)

    def test_expense_when_required_field_missing_rejects(self):
        """Test that required fields are enforced."""
        grant = self._grant()

        with self.assertRaises(ValidationError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "description": "Test",
                }
            )

        with self.assertRaises(ValidationError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "category_id": self.category_a.id,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                }
            )

        with self.assertRaises(ValidationError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                    "description": "Test",
                }
            )

        with self.assertRaises(ValidationError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                {
                    "grant_id": grant.id,
                    "category_id": self.category_a.id,
                    "amount": 50,
                    "expense_date": "2026-05-15",
                }
            )

    def test_expense_when_batch_create_contains_one_invalid_creates_none(self):
        """Test that batch create fails atomically if one record is invalid."""
        grant = self._grant()

        with self.assertRaises(ValidationError):
            self._model("ngo.expense.request", self.requester, self.company_a).create(
                [
                    {
                        "grant_id": grant.id,
                        "category_id": self.category_a.id,
                        "amount": 50,
                        "expense_date": "2026-05-15",
                        "description": "Valid",
                    },
                    {
                        "grant_id": grant.id,
                        "category_id": self.category_a.id,
                        "amount": 0,
                        "expense_date": "2026-05-15",
                        "description": "Invalid",
                    },
                ]
            )

        self.assertEqual(self.env["ngo.expense.request"].search_count([]), 0)

    def test_expense_access_when_loaded_contains_workflow_and_draft_delete_boundaries(self):
        """Test that writes support workflow and deletion remains draft-only."""
        write_access = self.env["ir.access"].search(
            [
                ("model_id", "=", "ngo.expense.request"),
                ("name", "=", "Expense request workflow write boundary"),
            ]
        )
        delete_access = self.env["ir.access"].search(
            [
                ("model_id", "=", "ngo.expense.request"),
                ("name", "=", "Expense request draft-only deletion"),
            ]
        )
        self.assertEqual(len(write_access), 1)
        self.assertEqual(len(delete_access), 1)
        self.assertEqual(write_access.operation, "u")
        self.assertEqual(write_access.domain, "[]")
        self.assertEqual(delete_access.operation, "d")
        self.assertIn("draft", delete_access.domain)
