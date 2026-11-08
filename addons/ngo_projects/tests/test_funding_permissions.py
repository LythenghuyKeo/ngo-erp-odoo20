"""Exercise the combined Odoo Project and NGO authorization boundary."""

from unittest import TestCase

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestFundingPermissions(FundingCase):
    def test_roles_when_native_or_portal_have_no_ngo_authority(self):
        for user in (self.native_admin, self.employee, self.portal):
            self.assertFalse(self.env["project.project"].with_user(user).env.su)
            self.assertFalse(user.has_group("ngo_projects.group_ngo_project_viewer"))
        self.assertFalse(self.manager.has_group("ngo_projects.group_funding_approver"))
        self.assertFalse(self.grant_manager.has_group("ngo_projects.group_funding_approver"))
        self.assertFalse(self.approver.has_group("ngo_projects.group_ngo_project_manager"))

    def test_project_when_other_manager_or_viewer_writes_denies_without_mutation(self):
        project = self._project()
        for user in (
            self.other_manager,
            self.viewer,
            self.approver,
            self.native_admin,
            self.portal,
        ):
            with self.subTest(user=user.login), TestCase.assertRaises(self, AccessError):
                project.with_user(user).write({"name": "Forbidden"})
            project.invalidate_recordset()
            self.assertEqual(project.name, "NGO Funding Test Project")
        project.write({"name": "Authorized Rename"})
        self.assertEqual(project.name, "Authorized Rename")

    def test_project_when_native_roles_read_search_or_export_excludes_ngo_records(self):
        project = self._project(privacy_visibility="followers")
        for user in (self.native_admin, self.employee, self.portal):
            denied = project.with_user(user)
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                denied.read(["name"])
            export_error = (AccessError, UserError) if user == self.portal else AccessError
            with self.subTest(user=user.login), self.assertRaises(export_error):
                denied.export_data(["name", "ngo_budget_amount"])
            visible = self.env["project.project"].with_user(user).search([("id", "=", project.id)])
            self.assertFalse(visible)
        self.assertEqual(project.with_user(self.viewer).read(["name"])[0]["name"], project.name)

    def test_create_when_native_admin_forces_ngo_flag_or_default_denies_authority(self):
        model = self._model("project.project", self.native_admin)
        values = {"name": "Bypassed NGO", "ngo_code": "BYPASS", "company_id": self.company_a.id}
        for model, extra in (
            (model, {"is_ngo_project": True}),
            (model.with_context(default_is_ngo_project=True), {}),
        ):
            with self.subTest(extra=extra), self.assertRaises(AccessError):
                model.create({**values, **extra})

    def test_allocations_when_viewer_native_or_grant_roles_mutate_denies_direct_calls(self):
        allocation = self._allocation()
        before = self._snapshot(allocation)
        for user in (
            self.viewer,
            self.other_manager,
            self.grant_manager,
            self.native_admin,
            self.employee,
            self.portal,
        ):
            for operation in (
                lambda user=user: allocation.with_user(user).write({"amount": 200}),
                lambda user=user: allocation.with_user(user).action_approve(),
                lambda user=user: allocation.with_user(user).action_cancel(),
                lambda user=user: allocation.with_user(user).action_return_to_draft(),
            ):
                with self.subTest(user=user.login), TestCase.assertRaises(self, AccessError):
                    operation()
                allocation.invalidate_recordset()
                self.assertEqual(self._snapshot(allocation), before)

    def test_preparer_when_deciding_without_funding_role_denies_own_allocation(self):
        allocation = self._allocation()
        for action in ("action_approve", "action_cancel", "action_return_to_draft"):
            with self.subTest(action=action), self.assertRaises(AccessError):
                getattr(allocation, action)()
        self.assertEqual(allocation.state, "draft")

    def test_approver_when_not_project_manager_cannot_prepare_allocation_or_project(self):
        project = self._project()
        grant = self._grant()
        with self.assertRaises(AccessError):
            self._allocation(project=project, grant=grant, user=self.approver)
        with self.assertRaises(AccessError):
            self._project(code="APPROVER", manager=self.approver)

    def test_sensitive_fields_when_only_grant_role_reads_are_not_exposed(self):
        allocation = self._allocation()
        grant = allocation.grant_id.with_user(self.grant_manager)
        with self.assertRaises(AccessError):
            grant.read(["ngo_allocated_amount"])
        with self.assertRaises(AccessError):
            grant.read(["allocation_ids"])
        self.assertEqual(allocation.with_user(self.viewer).read(["amount"])[0]["amount"], 100)

    def test_state_audit_and_endpoints_when_written_or_created_directly_reject_bypass(self):
        allocation = self._allocation()
        replacement = self._project(code="REPLACEMENT")
        for values in (
            {"state": "approved"},
            {"ever_approved": True},
            {"approved_by": self.approver.id},
            {"approved_on": fields.Datetime.now()},
            {"project_id": replacement.id},
            {"grant_id": self._grant().id},
            {"company_id": self.company_b.id},
            {"currency_id": self.company_b.currency_id.id},
        ):
            with self.subTest(values=values), self.assertRaises((AccessError, UserError)):
                self._as_approver(allocation).with_context(allow_funding_write=True).write(values)
        model = self._model("ngo.project.grant.allocation", self.manager)
        base = {
            "project_id": replacement.id,
            "grant_id": allocation.grant_id.id,
            "amount": 100,
            "date_start": "2026-02-01",
            "date_end": "2026-11-30",
        }
        for values in (
            {"state": "approved"},
            {"ever_approved": True},
            {"approved_by": self.approver.id},
            {"approved_on": fields.Datetime.now()},
        ):
            with self.subTest(values=values), self.assertRaises((AccessError, UserError)):
                model.create({**base, **values})

    def test_context_defaults_when_supplied_cannot_forge_approval_or_related_company(self):
        project = self._project()
        model = self._model("ngo.project.grant.allocation", self.manager).with_context(
            default_state="approved",
            default_ever_approved=True,
            default_approved_by=self.approver.id,
            default_approved_on=fields.Datetime.now(),
            default_company_id=self.company_b.id,
        )
        values = {
            "project_id": project.id,
            "grant_id": self._grant().id,
            "amount": 100,
            "date_start": "2026-02-01",
            "date_end": "2026-11-30",
        }
        try:
            allocation = model.create(values)
        except (AccessError, UserError):
            return
        self.assertEqual(allocation.state, "draft")
        self.assertFalse(
            allocation.ever_approved or allocation.approved_by or allocation.approved_on
        )
        self.assertEqual(allocation.company_id, self.company_a)

    def test_history_when_approver_or_superuser_mutates_public_orm_rejects_forgery(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        event = allocation.event_ids
        for record in (event.with_user(self.approver), event.sudo()):
            with self.assertRaises(AccessError):
                record.write({"reason": "Forged reason"})
            with self.assertRaises(AccessError):
                record.unlink()
            with self.assertRaises(AccessError):
                record.create(
                    {
                        "allocation_id": allocation.id,
                        "action": "approve",
                        "actor_id": self.approver.id,
                        "amount": 999,
                    }
                )
        self.assertEqual(event.amount, 100)

    def test_cross_company_when_user_has_only_a_denies_b_grants_projects_allocations_and_history(
        self,
    ):
        project = self._project(company=self.company_b)
        allocation = self._allocation(project=project, grant=self._grant(company=self.company_b))
        allocation.with_user(self.preparer_approver).with_context(
            allowed_company_ids=[self.company_a.id, self.company_b.id]
        ).action_approve()
        for record, names in (
            (project, ["name"]),
            (allocation, ["amount"]),
            (allocation.event_ids, ["action"]),
            (allocation.grant_id, ["name"]),
        ):
            with self.subTest(model=record._name), self.assertRaises(AccessError):
                record.with_user(self.viewer).with_context(
                    allowed_company_ids=[self.company_a.id]
                ).read(names)

    def test_company_when_new_grant_explicitly_unassigned_or_donor_mismatches_rejects(self):
        for company_id in (False,):
            with self.assertRaises(ValidationError):
                self._grant(active=False, company_id=company_id)
        company_donor = self.donor.copy(
            {"name": "Company B Donor", "is_donor": True, "company_id": self.company_b.id}
        )
        # Both companies are readable, so rejection must come from the company
        # invariant rather than the contact read boundary.
        model = self._model("ngo.grant", self.grant_manager).with_context(
            allowed_company_ids=[self.company_a.id, self.company_b.id]
        )
        with self.assertRaises(ValidationError):
            model.create(
                {
                    "name": "Mismatched company award",
                    "amount": 100,
                    "company_id": self.company_a.id,
                    "currency_id": self.company_a.currency_id.id,
                    "donor_id": company_donor.id,
                }
            )

    def test_donor_company_when_changed_to_conflict_rejects_existing_grants(self):
        grant = self._grant()
        with self.assertRaises((ValidationError, UserError)):
            self.donor.write({"company_id": self.company_b.id})
        self.assertFalse(self.donor.company_id)
        self.assertEqual(grant.donor_id, self.donor)

    def test_company_currency_when_any_funding_history_exists_rejects_redenomination(self):
        self._allocation()
        currency = self.env.ref("base.EUR")
        if currency == self.company_a.currency_id:
            currency = self.env.ref("base.USD")
        with self.assertRaises((ValidationError, UserError)):
            self.company_a.write({"currency_id": currency.id})

    def test_tasks_when_native_admin_moves_ordinary_task_cannot_bypass_ngo_parent(self):
        project = self._project()
        ordinary = self.env["project.project"].create({"name": "NGO11 Ordinary Task Source"})
        task = self.env["project.task"].create(
            {"name": "NGO11 Ordinary Task", "project_id": ordinary.id}
        )
        with TestCase.assertRaises(self, AccessError):
            task.with_user(self.native_admin).write({"project_id": project.id})
        task.invalidate_recordset()
        self.assertEqual(task.project_id, ordinary)
        ngo_task = (
            self.env["project.task"]
            .with_user(self.manager)
            .create(
                {
                    "name": "NGO11 Restricted Task",
                    "project_id": project.id,
                }
            )
        )
        with self.assertRaises(AccessError):
            ngo_task.with_user(self.native_admin).read(["name"])

    def test_decision_when_project_has_native_followers_does_not_post_financial_chatter(self):
        allocation = self._allocation()
        project = allocation.project_id
        project.message_subscribe(partner_ids=[self.portal.partner_id.id])
        messages = self.env["mail.message"]
        domain = [("model", "=", "project.project"), ("res_id", "=", project.id)]
        before = messages.search_count(domain)
        self._as_approver(allocation).action_approve()
        self.assertEqual(messages.search_count(domain), before)
        for user in (self.native_admin, self.employee, self.portal):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                allocation.event_ids.with_user(user).read(["amount", "reason"])

    def test_donor_merge_when_previously_funded_legacy_grant_rejects_identity_rewrite(self):
        from odoo.addons.ngo_grants.models.grant import NgoGrant as BaseGrant

        project = self._project()
        grant = self._grant()
        allocation = self._allocation(project=project, grant=grant)
        self._as_approver(allocation).action_approve()
        # Reproduce historical provenance through the trusted fixture-only parent API.
        super(BaseGrant, grant).write({"legacy_approval": True})
        contact = self.env["res.partner"].create({"name": "NGO11 Merge Destination"})
        wizard = self.env["base.partner.merge.automatic.wizard"].with_user(self.grant_manager)
        with self.assertRaises(UserError):
            wizard._merge((self.donor | contact).ids, dst_partner=contact, extra_checks=False)
        self.assertEqual(grant.donor_id, self.donor)
        self.assertTrue(self.donor.exists())

    def test_identity_when_legacy_funding_was_approved_remains_frozen_after_return(self):
        from odoo.addons.ngo_grants.models.grant import NgoGrant as BaseGrant

        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        grant = allocation.grant_id.with_user(self.grant_manager)
        super(BaseGrant, grant).write({"legacy_approval": True})
        self._as_approver(allocation).write({"decision_reason": "Prepare an unused amendment"})
        self._as_approver(allocation).action_return_to_draft()
        new_donor = self.env["res.partner"].create({"name": "Other NGO11 Donor", "is_donor": True})
        currency = self.env.ref("base.EUR")
        if currency == grant.currency_id:
            currency = self.env.ref("base.USD")
        for values in ({"donor_id": new_donor.id}, {"currency_id": currency.id}):
            with self.subTest(values=values), self.assertRaises(UserError):
                grant.write(values)
        self.assertEqual(grant.donor_id, self.donor)
        self.assertEqual(grant.currency_id, self.company_a.currency_id)

    def test_grant_company_when_linked_draft_cannot_move_even_for_multi_company_manager(self):
        allocation = self._allocation()
        grant = allocation.grant_id.with_user(self.grant_manager).with_context(
            allowed_company_ids=[self.company_a.id, self.company_b.id]
        )
        with self.assertRaises(UserError):
            grant.write({"company_id": self.company_b.id})
        self.assertEqual(grant.company_id, self.company_a)

    def test_customer_merge_when_destination_cross_company_rejects_native_fk_reassignment(self):
        from odoo.tests.common import new_test_user

        manager = new_test_user(
            self.env,
            login="ngo11_customer_merge_manager",
            groups="ngo_projects.group_ngo_project_manager,base.group_partner_manager",
            company_id=self.company_a.id,
            company_ids=[(6, 0, [self.company_a.id, self.company_b.id])],
        )
        customer = self.env["res.partner"].create(
            {
                "name": "NGO11 Source Customer",
                "company_id": self.company_a.id,
            }
        )
        destination = self.env["res.partner"].create(
            {
                "name": "NGO11 Foreign Destination",
                "company_id": self.company_b.id,
            }
        )
        project = self._project(manager=manager, partner_id=customer.id)
        wizard = (
            self.env["base.partner.merge.automatic.wizard"]
            .with_user(manager)
            .with_context(allowed_company_ids=[self.company_a.id, self.company_b.id])
        )
        with TestCase.assertRaises(self, (ValidationError, UserError)):
            wizard._merge((customer | destination).ids, dst_partner=destination, extra_checks=False)
        project.invalidate_recordset()
        self.assertTrue(customer.exists())
        self.assertEqual(project.partner_id, customer)
        self.assertEqual(project.company_id, self.company_a)

    def test_customer_merge_when_shared_or_same_company_destination_preserves_project_owner(self):
        from odoo.tests.common import new_test_user

        manager = new_test_user(
            self.env,
            login="ngo11_allowed_customer_merge",
            groups="ngo_projects.group_ngo_project_manager,base.group_partner_manager",
            company_id=self.company_a.id,
            company_ids=[(6, 0, self.company_a.ids)],
        )
        wizard = self.env["base.partner.merge.automatic.wizard"].with_user(manager)
        for label, company_id in (("shared", False), ("same", self.company_a.id)):
            customer = self.env["res.partner"].create(
                {
                    "name": f"NGO11 {label} source customer",
                    "company_id": self.company_a.id,
                }
            )
            destination = self.env["res.partner"].create(
                {
                    "name": f"NGO11 {label} destination",
                    "company_id": company_id,
                }
            )
            project = self._project(code=f"MERGE-{label}", manager=manager, partner_id=customer.id)
            allocation = self._allocation(project=project, user=manager)
            self._as_approver(allocation).action_approve()
            wizard._merge((customer | destination).ids, dst_partner=destination, extra_checks=False)
            project.invalidate_recordset()
            self.assertFalse(customer.exists())
            self.assertEqual(project.partner_id, destination)
            self.assertEqual(project.company_id, self.company_a)
