from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase, new_test_user
from psycopg2 import IntegrityError

from ..hooks import pre_init_hook


@tagged("post_install", "-at_install")
class TestNgoFunding(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root = cls.env(su=True)
        cls.viewer = new_test_user(
            cls.root, login="ngo_viewer", groups="ngo_projects.group_ngo_viewer"
        )
        cls.manager = new_test_user(
            cls.root, login="ngo_manager", groups="ngo_projects.group_ngo_manager"
        )
        cls.other_manager = new_test_user(
            cls.root, login="ngo_manager_other", groups="ngo_projects.group_ngo_manager"
        )
        cls.approver = new_test_user(
            cls.root, login="ngo_approver", groups="ngo_projects.group_funding_approver"
        )
        cls.internal = new_test_user(cls.root, login="ngo_internal", groups="base.group_user")
        cls.portal = new_test_user(cls.root, login="ngo_portal", groups="base.group_portal")
        cls.donor = cls.root["res.partner"].create({"name": "Funding Test Donor"})

    def project(self, code="NGO-TEST", **overrides):
        values = {
            "name": "Community Health",
            "is_ngo_project": True,
            "ngo_code": code,
            "company_id": self.env.company.id,
            "user_id": self.manager.id,
            "ngo_budget_amount": 100,
            "description": "Health outreach programme",
            "date_start": "2026-01-01",
            "date": "2026-12-31",
            "privacy_visibility": "employees",
        }
        values.update(overrides)
        return self.root["project.project"].create(values).with_user(self.manager)

    def grant(self, amount=100, **overrides):
        values = {
            "name": "Funding Grant",
            "donor_id": self.donor.id,
            "amount": amount,
            "company_id": self.env.company.id,
            "currency_id": self.env.company.currency_id.id,
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        }
        values.update(overrides)
        grant = self.root["ngo.grant"].create(values).with_user(self.approver)
        grant.action_activate()
        return grant

    def allocation(self, project=None, grant=None, amount=100, **overrides):
        project = project if project is not None else self.project()
        grant = grant if grant is not None else self.grant()
        values = {
            "project_id": project.id,
            "grant_id": grant.id,
            "amount": amount,
            "date_start": "2026-01-01",
            "date_end": "2026-12-31",
        }
        values.update(overrides)
        return self.env["ngo.project.grant.allocation"].with_user(self.manager).create(values)

    def approve(self, row):
        row.with_user(self.approver).action_approve()

    def test_standard_project_unchanged(self):
        admin = new_test_user(
            self.root, login="ordinary_project_admin", groups="project.group_project_manager"
        )
        project = self.env["project.project"].with_user(admin).create({"name": "Ordinary Project"})
        self.assertFalse(project.is_ngo_project)
        self.assertFalse(project.sudo().ngo_code)
        project.write({"name": "Renamed ordinary project"})
        copied = project.copy()
        self.assertFalse(copied.is_ngo_project)

    def test_draft_requirements_and_normalized_code(self):
        for overrides in (
            {"ngo_code": " "},
            {"company_id": False},
            {"name": " "},
            {"ngo_budget_amount": -1},
        ):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.project(**overrides)
        project = self.project(" health-01 ")
        self.assertEqual(project.ngo_code, "HEALTH-01")
        project.write({"active": False})
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.project("health-01")

    def test_cofunding_and_shared_grant_exact_limits(self):
        first = self.project("P1", ngo_budget_amount=90)
        second = self.project("P2", ngo_budget_amount=70)
        g1, g2 = self.grant(100), self.grant(60)
        for project, grant, amount in ((first, g1, 60), (second, g1, 40), (first, g2, 30)):
            self.approve(self.allocation(project, grant, amount))
        self.assertEqual(first.ngo_funded_amount, 90)
        self.assertEqual(second.ngo_funding_gap, 30)
        self.assertEqual(g1.allocated_amount, 100)
        self.assertEqual(g2.unallocated_amount, 30)
        self.approve(self.allocation(second, g2, 30))
        self.assertEqual(second.ngo_funding_gap, 0)

    def test_overallocation_rejected_on_both_parents(self):
        grant = self.grant()
        self.approve(self.allocation(self.project("A"), grant, 80))
        row = self.allocation(self.project("B"), grant, 21)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.approve(row)
        project = self.project("C", ngo_budget_amount=50)
        row = self.allocation(project, self.grant(), 51)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.approve(row)

    def test_positive_finite_amount_and_duplicate_pair(self):
        project, grant = self.project(), self.grant()
        for amount in (0, -1, 0.001, float("nan"), float("inf")):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.allocation(project, grant, amount)
        self.allocation(project, grant, 1)
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.allocation(project, grant, 2)

    def test_approval_requires_complete_dates(self):
        row = self.allocation(grant=self.grant(start_date=False))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.approve(row)

    def test_period_within_both_parents_and_sequential_grants(self):
        project = self.project()
        first = self.grant(end_date="2026-06-30")
        row = self.allocation(project, first, 50, date_end="2026-06-30")
        self.approve(row)
        second = self.grant(start_date="2026-07-01")
        self.approve(self.allocation(project, second, 50, date_start="2026-07-01"))
        self.assertEqual(project.ngo_funded_amount, 100)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            first.write({"end_date": "2026-06-29"})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            project.with_user(self.approver).write({"date_start": "2026-01-02"})

    def test_parent_amount_reductions_revalidate(self):
        row = self.allocation(amount=60)
        self.approve(row)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.grant_id.with_user(self.approver).write({"amount": 59})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.project_id.with_user(self.approver).write({"ngo_budget_amount": 59})

    def test_partial_funding_lifecycle_and_terminal_guard(self):
        row = self.allocation(amount=50)
        self.approve(row)
        project = row.project_id
        project.action_ngo_activate()
        self.assertEqual(project.ngo_funding_gap, 50)
        with self.assertRaises(UserError), self.cr.savepoint():
            project.write({"ngo_state": "draft"})
        project.action_ngo_hold()
        project.action_ngo_activate()
        project.action_ngo_close()
        with self.assertRaises(UserError), self.cr.savepoint():
            project.action_ngo_activate()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.allocation(project, self.grant(), 1)

    def test_activation_requires_funding_and_meaningful_fields(self):
        project = self.project()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            project.action_ngo_activate()
        self.approve(self.allocation(project, self.grant(), 20))
        for values in (
            {"description": "<p><br></p>"},
            {"date_start": False},
            {"date": False},
            {"user_id": False},
        ):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                project.with_user(self.approver).write(dict(values, ngo_state="active"))
        inactive = new_test_user(
            self.root, login="ngo_inactive_manager", groups="ngo_projects.group_ngo_manager"
        )
        inactive.active = False
        with self.assertRaises(ValidationError), self.cr.savepoint():
            project.with_user(self.approver).write({"user_id": inactive.id, "ngo_state": "active"})

    def test_active_grant_required_for_approval_and_activation(self):
        row = self.allocation()
        row.grant_id.with_user(self.approver).action_close()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.approve(row)
        other = self.allocation(self.project("OTHER"), self.grant(), 40)
        self.approve(other)
        other.grant_id.with_user(self.approver).action_close()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            other.project_id.action_ngo_activate()

    def test_cannot_remove_last_active_funding(self):
        row = self.allocation()
        self.approve(row)
        row.project_id.action_ngo_activate()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.with_user(self.approver).action_cancel()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.with_user(self.approver).action_amend("Change ceiling")
        row.project_id.action_ngo_hold()
        row.project_id.action_ngo_cancel()
        row.with_user(self.approver).action_cancel()

    def test_draft_cancel_reset_and_approved_history_retained(self):
        row = self.allocation()
        approver_row = row.with_user(self.approver)
        approver_row.action_cancel()
        with self.assertRaises(UserError), self.cr.savepoint():
            approver_row.unlink()
        approver_row.action_reset_draft()
        approver_row.action_approve()
        self.assertEqual(row.approved_by, self.approver)
        self.assertTrue(row.approved_on)
        with self.assertRaises(UserError), self.cr.savepoint():
            row.write({"amount": 70})
        approver_row.action_amend("Donor-approved ceiling adjustment")
        self.assertEqual(row.state, "draft")
        self.assertTrue(row.approved_by)
        with self.assertRaises(UserError), self.cr.savepoint():
            approver_row.unlink()
        row.write({"amount": 70})
        approver_row.action_approve()
        self.assertEqual(row.project_id.ngo_funded_amount, 70)

    def test_amendment_wizard_and_obligation_hook(self):
        row = self.allocation()
        self.approve(row)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.with_user(self.approver).action_amend(" ")
        wizard = (
            self.env["ngo.allocation.amend.wizard"]
            .with_user(self.approver)
            .create({"allocation_id": row.id, "reason": "Correct eligible period"})
        )
        wizard.action_apply()
        self.assertEqual(row.state, "draft")
        self.approve(row)
        model = type(self.env["ngo.project.grant.allocation"])
        with patch.object(model, "_check_no_obligations", side_effect=ValidationError("Committed")):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                row.with_user(self.approver).action_cancel()

    def test_archive_and_closed_grant_retain_totals(self):
        row = self.allocation(amount=40)
        self.approve(row)
        row.grant_id.with_user(self.approver).action_close()
        row.project_id.write({"active": False})
        self.assertEqual(row.project_id.ngo_funded_amount, 40)
        self.assertEqual(row.grant_id.allocated_amount, 40)

    def test_copy_has_new_code_draft_and_no_funding(self):
        row = self.allocation()
        self.approve(row)
        with self.assertRaises(UserError), self.cr.savepoint():
            row.project_id.copy()
        copied = row.project_id.copy({"ngo_code": "COPY"})
        self.assertEqual(copied.ngo_state, "draft")
        self.assertFalse(copied.ngo_allocation_ids)
        self.assertFalse(copied.ngo_funded_amount)
        copied_grant = row.grant_id.with_user(self.approver).copy()
        self.assertEqual(copied_grant.state, "draft")
        self.assertFalse(copied_grant.allocation_ids)

    def test_ownership_scope_and_donor_currency_frozen(self):
        row = self.allocation()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.project_id.write({"is_ngo_project": False})
        self.approve(row)
        other_donor = self.root["res.partner"].create({"name": "Other Donor"})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.grant_id.with_user(self.approver).write({"donor_id": other_donor.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            row.project_id.sudo().unlink()
        with self.assertRaises(UserError), self.cr.savepoint():
            row.grant_id.sudo().unlink()

    def test_currency_and_company_mismatch_rejected(self):
        project = self.project()
        currency = (
            self.root["res.currency"]
            .with_context(active_test=False)
            .search([("id", "!=", project.currency_id.id)], limit=1)
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.allocation(project, self.grant(currency_id=currency.id))
        company = self.root["res.company"].create({"name": "Another NGO"})
        grant = self.root["ngo.grant"].create(
            {
                "name": "Other company grant",
                "donor_id": self.donor.id,
                "amount": 100,
                "company_id": company.id,
            }
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.allocation(project, grant)

    def test_viewer_manager_and_unprivileged_access(self):
        row = self.allocation()
        self.assertFalse(
            self.env["ngo.project.grant.allocation"]
            .with_user(self.viewer)
            .search([("id", "=", row.id)])
        )
        for user in (self.viewer, self.manager, self.internal, self.portal):
            with self.assertRaises(AccessError), self.cr.savepoint():
                row.with_user(user).action_approve()
        self.approve(row)
        self.assertEqual(row.with_user(self.viewer).amount, 100)
        for user in (self.viewer, self.other_manager):
            with self.assertRaises((AccessError, UserError)), self.cr.savepoint():
                row.with_user(user).write({"amount": 80})
        for user in (self.internal, self.portal):
            with self.assertRaises(AccessError), self.cr.savepoint():
                row.with_user(user).read(["amount"])
            with self.assertRaises(AccessError), self.cr.savepoint():
                row.project_id.with_user(user).read(["ngo_funded_amount"])

    def test_direct_write_and_create_bypasses_rejected(self):
        row = self.allocation()
        for vals in (
            {"state": "approved"},
            {"approved_by": self.approver.id},
            {"project_id": self.project("OTHER").id},
        ):
            with self.assertRaises(AccessError), self.cr.savepoint():
                row.with_user(self.approver).with_context(ngo_skip_checks=True).write(vals)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.allocation(self.project("THIRD"), self.grant(), state="approved")
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.allocation(self.project("FOURTH"), self.grant(), approved_by=self.approver.id)
        with self.assertRaises(UserError), self.cr.savepoint():
            row.grant_id.with_user(self.approver).write({"state": "draft"})

    def test_context_defaults_cannot_forge_approval_or_active_projects(self):
        project = (
            self.env["project.project"]
            .with_user(self.manager)
            .with_context(
                default_is_ngo_project=True, default_ngo_code=" ctx-01 ", default_ngo_state="active"
            )
            .create({"name": "Context Draft"})
        )
        self.assertEqual(project.ngo_state, "draft")
        self.assertEqual(project.ngo_code, "CTX-01")
        grant = self.grant()
        row = (
            self.env["ngo.project.grant.allocation"]
            .with_user(self.manager)
            .with_context(
                default_project_id=project.id,
                default_grant_id=grant.id,
                default_state="approved",
                default_approved_by=self.approver.id,
                default_approved_on="2026-01-01 00:00:00",
            )
            .create({"amount": 10})
        )
        self.assertEqual(row.state, "draft")
        self.assertFalse(row.approved_by)
        self.assertFalse(row.approved_on)

    def test_company_currency_change_cannot_invalidate_history(self):
        row = self.allocation()
        self.approve(row)
        other_currency = (
            self.root["res.currency"]
            .with_context(active_test=False)
            .search([("id", "!=", self.env.company.currency_id.id)], limit=1)
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env.company.sudo().write({"currency_id": other_currency.id})

    def test_ordinary_project_admin_cannot_edit_ngo_project_without_role(self):
        admin = new_test_user(
            self.root, login="standard_project_admin", groups="project.group_project_manager"
        )
        project = self.project()
        with self.assertRaises(AccessError), self.cr.savepoint():
            project.with_user(admin).write({"name": "Unauthorized edit"})

    def test_cross_company_records_are_hidden(self):
        company = self.root["res.company"].create({"name": "Restricted Funding Company"})
        project = self.root["project.project"].create(
            {
                "name": "Other-company NGO Project",
                "is_ngo_project": True,
                "ngo_code": "OTHER-COMPANY",
                "company_id": company.id,
                "user_id": self.manager.id,
                "ngo_budget_amount": 100,
            }
        )
        grant = self.root["ngo.grant"].create(
            {
                "name": "Other-company Grant",
                "donor_id": self.donor.id,
                "amount": 100,
                "company_id": company.id,
                "currency_id": company.currency_id.id,
            }
        )
        row = self.root["ngo.project.grant.allocation"].create(
            {
                "project_id": project.id,
                "grant_id": grant.id,
                "amount": 10,
            }
        )
        for record, field in ((project, "name"), (grant, "amount"), (row, "amount")):
            with self.assertRaises(AccessError), self.cr.savepoint():
                record.with_user(self.approver).read([field])

    def test_same_day_project_and_allocation_are_valid(self):
        project = self.project(date_start="2026-05-01", date="2026-05-01")
        row = self.allocation(
            project, self.grant(), 10, date_start="2026-05-01", date_end="2026-05-01"
        )
        self.approve(row)
        project.action_ngo_activate()
        self.assertEqual(project.ngo_state, "active")

    def test_stage_cannot_bypass_financial_lifecycle(self):
        row = self.allocation()
        stage = self.root["project.project.stage"].create({"name": "Funding Closed", "fold": True})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.project_id.sudo().write({"stage_id": stage.id})
        open_stage = self.root["project.project.stage"].create({"name": "Funding Open"})
        row.project_id.sudo().write({"stage_id": open_stage.id})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            open_stage.write({"fold": True})

    def test_company_backfill_requires_explicit_mapping(self):
        grant = self.grant()
        with self.cr.savepoint():
            self.cr.execute("ALTER TABLE ngo_grant ALTER COLUMN company_id DROP NOT NULL")
            self.cr.execute("UPDATE ngo_grant SET company_id = NULL WHERE id = %s", [grant.id])
            with self.assertRaises(UserError), self.cr.savepoint():
                pre_init_hook(self.root)
            self.root["ir.config_parameter"].set_str(
                "ngo_projects.grant_company_map", '{"%s": %s}' % (grant.id, self.env.company.id)
            )
            pre_init_hook(self.root)
            grant.invalidate_recordset(["company_id"])
            self.assertEqual(grant.company_id, self.env.company)

    def test_form_can_create_project_and_draft_allocation(self):
        with Form(self.env["project.project"].with_user(self.manager)) as form:
            form.name = "Form NGO Project"
            form.is_ngo_project = True
            form.ngo_code = "FORM"
            form.company_id = self.env.company
        project = form.record
        grant = self.grant()
        with Form(self.env["ngo.project.grant.allocation"].with_user(self.manager)) as form:
            form.project_id = project
            form.grant_id = grant
            form.amount = 10
        self.assertEqual(form.record.state, "draft")
