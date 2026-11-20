import psycopg2
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestNgoProject(FundingCase):
    def test_registry_when_created_with_code_company_manager_and_dates_persists_native_fields(self):
        project = self._project(code="  ngo11 / alpha  ")
        self.assertEqual(project.ngo_code, "NGO11 / ALPHA")
        self.assertEqual(project.ngo_state, "draft")
        self.assertEqual(project.user_id, self.manager)
        self.assertEqual(project.company_id, self.company_a)
        self.assertEqual(project.currency_id, self.company_a.currency_id)
        self.assertFalse(project.allocation_ids)

    def test_code_when_duplicate_in_company_including_archived_rejects_insert(self):
        project = self._project(code=" UNIQUE ")
        project.action_archive()
        with self.assertRaises((ValidationError, psycopg2.IntegrityError)):
            self._project(code="unique")
            self.env.flush_all()
        other = self._project(code="unique", company=self.company_b)
        self.assertEqual(other.ngo_code, "UNIQUE")

    def test_registry_when_code_or_company_invalid_rejects_create(self):
        for values in ({"ngo_code": "  "}, {"company_id": False}):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self._project(**values)

    def test_dates_when_reversed_or_one_sided_rejects_without_native_silent_normalization(self):
        for values in (
            {"date_start": "2027-01-01"},
            {"date_start": False},
            {"date": False},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self._project(**values)
        project = self._project(date_start="2026-01-01", date="2026-01-01")
        self.assertEqual(project.date_start, project.date)
        with self.assertRaises(ValidationError):
            project.write({"date": False})
        self.assertTrue(project.date_start and project.date)

    def test_manager_when_inactive_external_or_wrong_company_rejects_assignment(self):
        project = self._project()
        for manager in (self.portal, self.manager_b, self.viewer):
            with self.subTest(manager=manager.login), self.assertRaises(ValidationError):
                project.write({"user_id": manager.id})
        self.other_manager.active = False
        with self.assertRaises(ValidationError):
            project.write({"user_id": self.other_manager.id})
        self.assertEqual(project.user_id, self.manager)

    def test_activation_when_called_or_written_directly_remains_deferred(self):
        project = self._project()
        with self.assertRaises(UserError):
            project.action_ngo_activate()
        for state in ("active", "on_hold", "closed", "cancelled"):
            with self.subTest(state=state), self.assertRaises((UserError, AccessError)):
                project.write({"ngo_state": state})
            with self.subTest(state=state), self.assertRaises((UserError, AccessError)):
                self._project(code="BYPASS", ngo_state=state)
        self.assertEqual(project.ngo_state, "draft")

    def test_copy_when_code_missing_rejects_and_new_code_clears_associations(self):
        project = self._project()
        allocation = self._allocation(project=project)
        self._as_approver(allocation).action_approve()
        with self.assertRaises(UserError):
            project.copy()
        with self.assertRaises(UserError):
            project.copy_data()
        copied = project.copy(default={"ngo_code": "NGO11-COPY"})
        self.assertNotEqual(copied.id, project.id)
        self.assertEqual(copied.ngo_code, "NGO11-COPY")
        self.assertEqual(copied.ngo_state, "draft")
        self.assertFalse(copied.allocation_ids)
        self.assertEqual(copied.ngo_funded_amount, 0)
        self.assertEqual(project.ngo_funded_amount, 100)

    def test_defaults_when_copy_or_create_supplies_funding_cannot_carry_approval(self):
        project = self._project()
        allocation = self._allocation(project=project)
        self._as_approver(allocation).action_approve()
        model = self._model("project.project", self.manager).with_context(
            default_ngo_state="active", default_allocation_ids=[(4, allocation.id)]
        )
        try:
            copied = model.create(
                {
                    "name": "Context Copy",
                    "is_ngo_project": True,
                    "ngo_code": "CONTEXT",
                    "company_id": self.company_a.id,
                    "user_id": self.manager.id,
                }
            )
        except (UserError, AccessError):
            return
        self.assertEqual(copied.ngo_state, "draft")
        self.assertFalse(copied.allocation_ids)

    def test_archive_when_allocated_retains_links_totals_and_draft_state(self):
        project = self._project()
        allocation = self._allocation(project=project)
        self._as_approver(allocation).action_approve()
        project.action_archive()
        project.invalidate_recordset()
        allocation.invalidate_recordset()
        self.assertFalse(project.active)
        self.assertEqual(project.ngo_state, "draft")
        self.assertEqual(project.allocation_ids, allocation)
        self.assertEqual(project.ngo_funded_amount, 100)
        self.assertEqual(allocation.state, "approved")
        project.action_unarchive()
        self.assertTrue(project.active)
        self.assertEqual(allocation.state, "approved")

    def test_identity_when_any_allocation_exists_rejects_company_change_and_ngo_conversion(self):
        project = self._project(manager=self.preparer_approver)
        self._allocation(project=project, user=self.preparer_approver)
        project = project.with_context(allowed_company_ids=[self.company_a.id, self.company_b.id])
        for values in ({"company_id": self.company_b.id}, {"is_ngo_project": False}):
            with self.subTest(values=values), self.assertRaises((UserError, ValidationError)):
                project.write(values)
        self.assertTrue(project.is_ngo_project)
        self.assertEqual(project.company_id, self.company_a)

    def test_ordinary_project_when_native_admin_creates_edits_and_copies_preserves_behavior(self):
        project = self._model("project.project", self.native_admin).create(
            {"name": "Ordinary Native Project"}
        )
        project.write({"name": "Renamed Native Project"})
        copied = project.copy()
        self.assertFalse(project.is_ngo_project)
        self.assertFalse(project.sudo().ngo_code)
        self.assertFalse(copied.is_ngo_project)
        self.assertFalse(copied.sudo().allocation_ids)
        self.assertTrue(self._model("project.project", self.employee).browse(project.id).name)

    def test_manager_when_deactivated_or_removed_from_company_preserves_valid_assignment(self):
        project = self._project(manager=self.preparer_approver)
        with self.assertRaises(ValidationError):
            self.preparer_approver.write({"active": False})
        with self.assertRaises(ValidationError):
            self.preparer_approver.write(
                {"company_id": self.company_b.id, "company_ids": [(6, 0, [self.company_b.id])]}
            )
        self.assertTrue(self.preparer_approver.active)
        self.assertIn(project.company_id, self.preparer_approver.company_ids)

    def test_native_dependencies_when_foreign_company_supplied_reject_before_recomputation(self):
        plan = self.env["account.analytic.plan"].create({"name": "NGO11 Analytic Plan"})
        account = self.env["account.analytic.account"].create(
            {
                "name": "NGO11 Company B Analytic",
                "company_id": self.company_b.id,
                "plan_id": plan.id,
            }
        )
        customer = self.env["res.partner"].create(
            {"name": "NGO11 Company B Customer", "company_id": self.company_b.id}
        )
        project = self._project()
        for values in ({"account_id": account.id}, {"partner_id": customer.id}):
            with self.subTest(values=values), self.assertRaises((ValidationError, AccessError)):
                project.write(values)
        self.assertEqual(project.company_id, self.company_a)
        self.assertFalse(project.account_id)
        self.assertFalse(project.partner_id)

    def test_native_dependencies_when_owner_changes_reject_indirect_company_mutation(self):
        plan = self.env["account.analytic.plan"].create({"name": "NGO11 Retained Analytic Plan"})
        account = self.env["account.analytic.account"].create(
            {
                "name": "NGO11 Company A Analytic",
                "company_id": self.company_a.id,
                "plan_id": plan.id,
            }
        )
        customer = self.env["res.partner"].create(
            {"name": "NGO11 Company A Customer", "company_id": self.company_a.id}
        )
        project = self._project(account_id=account.id, partner_id=customer.id)
        self._allocation(project=project)
        for record in (account, customer):
            with self.subTest(model=record._name), self.assertRaises(ValidationError):
                record.write({"company_id": self.company_b.id})
        self.assertEqual(project.company_id, self.company_a)
        self.assertEqual(account.company_id, self.company_a)
        self.assertEqual(customer.company_id, self.company_a)

    def test_unassigned_unfunded_draft_when_admin_imports_remains_valid_but_uneditable_by_other_manager(
        self,
    ):
        project = self.env["project.project"].create(
            {
                "name": "NGO11 Unassigned Draft",
                "is_ngo_project": True,
                "ngo_code": "UNASSIGNED",
                "company_id": self.company_a.id,
                "user_id": False,
            }
        )
        self.assertFalse(project.user_id or project.date_start or project.date)
        self.assertEqual(project.ngo_budget_amount, 0)
        self.assertEqual(project.ngo_state, "draft")
        with self.assertRaises(AccessError):
            project.with_user(self.manager).write({"name": "Unassigned takeover"})

    def test_ordinary_import_when_ngo_only_values_supplied_does_not_store_funding_identity(self):
        project = self.env["project.project"].create(
            {
                "name": "NGO11 Ordinary Import",
                "is_ngo_project": False,
                "ngo_code": "NOT-A-REGISTRY-CODE",
                "ngo_state": "active",
                "ngo_budget_amount": 999,
            }
        )
        self.assertFalse(project.is_ngo_project)
        self.assertFalse(project.ngo_code)
        self.assertEqual(project.ngo_budget_amount, 0)

    def test_manager_group_when_removed_through_inverse_group_users_rejects_invalid_assignment(
        self,
    ):
        project = self._project()
        group = self.env.ref("ngo_projects.group_ngo_project_manager")
        with self.assertRaises(ValidationError):
            group.write({"user_ids": [(3, self.manager.id)]})
        self.manager.invalidate_recordset()
        self.assertTrue(self.manager.has_group("ngo_projects.group_ngo_project_manager"))
        self.assertEqual(project.user_id, self.manager)

    def test_context_relations_when_foreign_company_defaults_supplied_reject_before_create(self):
        plan = self.env["account.analytic.plan"].create({"name": "NGO11 Default Company Plan"})
        account = self.env["account.analytic.account"].create(
            {
                "name": "NGO11 Foreign Default Account",
                "company_id": self.company_b.id,
                "plan_id": plan.id,
            }
        )
        customer = self.env["res.partner"].create(
            {
                "name": "NGO11 Foreign Default Customer",
                "company_id": self.company_b.id,
            }
        )
        model = self._model("project.project", self.preparer_approver).with_context(
            allowed_company_ids=[self.company_a.id, self.company_b.id]
        )
        for field, record in (("account_id", account), ("partner_id", customer)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                model.with_context(**{f"default_{field}": record.id}).create(
                    {
                        "name": "NGO11 Context Relation",
                        "is_ngo_project": True,
                        "ngo_code": f"DEFAULT-{field}",
                        "company_id": self.company_a.id,
                        "user_id": self.preparer_approver.id,
                    }
                )

    def test_context_relations_when_shared_defaults_supplied_preserves_explicit_project_company(
        self,
    ):
        plan = self.env["account.analytic.plan"].create({"name": "NGO11 Shared Default Plan"})
        account = self.env["account.analytic.account"].create(
            {
                "name": "NGO11 Shared Default Account",
                "company_id": False,
                "plan_id": plan.id,
            }
        )
        customer = self.env["res.partner"].create({"name": "NGO11 Shared Default Customer"})
        project = (
            self._model("project.project", self.manager)
            .with_context(
                default_account_id=account.id,
                default_partner_id=customer.id,
            )
            .create(
                {
                    "name": "NGO11 Shared Context Project",
                    "is_ngo_project": True,
                    "ngo_code": "SHARED-DEFAULTS",
                    "company_id": self.company_a.id,
                    "user_id": self.manager.id,
                }
            )
        )
        self.assertEqual(project.account_id, account)
        self.assertEqual(project.partner_id, customer)
        self.assertEqual(project.company_id, self.company_a)
