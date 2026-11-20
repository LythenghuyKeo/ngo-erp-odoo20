from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user

from ..domain.grant_rules import next_grant_state, validate_grant


class TestGrant(TransactionCase):
    """Runs in an Odoo test database using real ORM transactions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.donor = cls.env["res.partner"].create({"name": "Test Donor", "is_donor": True})
        cls.viewer = new_test_user(
            cls.env,
            login="grant_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
        )
        cls.approver = new_test_user(
            cls.env,
            login="test_grant_approver",
            groups="ngo_grants.group_grant_approver",
        )
        cls.manager = new_test_user(
            cls.env,
            login="grant_manager",
            groups="base.group_user,ngo_grants.group_grant_manager",
        )
        cls.no_grant_access = new_test_user(
            cls.env, login="no_grant_access", groups="base.group_user"
        )

    def _create_grant(self, **overrides):
        values = {
            "name": "Test Grant",
            "donor_id": self.donor.id,
            "amount": 100.0,
            "agreement_reference": "TEST-AWARD",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        }
        values.update(overrides)
        return self.env["ngo.grant"].create(values)

    def test_grant_creation(self):
        grant = self._create_grant()
        self.assertEqual(grant.state, "draft")
        self.assertEqual(grant.amount, 100.0)

    def test_amount_cannot_be_negative(self):
        with self.assertRaises(ValidationError):
            self._create_grant(amount=-1)

    def test_grant_when_submitted_and_approved_activates_and_closes(self):
        grant = self._create_grant()
        grant = grant.with_user(self.manager)
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self.assertEqual(grant.state, "active")
        grant.action_close()
        self.assertEqual(grant.state, "closed")
        with self.assertRaises(UserError):
            grant.with_user(self.approver).action_activate()

    def test_pure_rules(self):
        with self.assertRaises(ValueError):
            validate_grant(0, None, None)
        self.assertEqual(next_grant_state("submitted", "approve"), "active")

    def test_viewer_can_read_but_not_mutate_grants(self):
        grant = self._create_grant()
        viewer_grants = self.env["ngo.grant"].with_user(self.viewer)
        self.assertEqual(viewer_grants.browse(grant.id).name, "Test Grant")
        with self.assertRaises(AccessError):
            viewer_grants.create({"name": "Viewer Grant", "donor_id": self.donor.id, "amount": 50})
        with self.assertRaises(AccessError):
            viewer_grants.browse(grant.id).write({"name": "Changed"})
        with self.assertRaises(AccessError):
            viewer_grants.browse(grant.id).action_activate()
        grant.with_user(self.manager).action_submit()
        grant.with_user(self.approver).action_approve()
        with self.assertRaises(AccessError):
            viewer_grants.browse(grant.id).action_close()

    def test_grant_when_manager_edits_submits_and_closes_succeeds(self):
        manager_grants = self.env["ngo.grant"].with_user(self.manager)
        grant = manager_grants.create(
            {
                "name": "Manager Grant",
                "donor_id": self.donor.id,
                "amount": 50,
                "agreement_reference": "MANAGER-AWARD",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )
        grant.write({"name": "Updated Manager Grant"})
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self.assertEqual(grant.state, "active")
        grant.action_close()
        self.assertEqual(grant.state, "closed")

    def test_user_without_grant_permissions_cannot_access_grants(self):
        grants = self.env["ngo.grant"].with_user(self.no_grant_access)
        with self.assertRaises(AccessError):
            grants.search([])
        with self.assertRaises(AccessError):
            grants.create({"name": "Unauthorized Grant", "donor_id": self.donor.id, "amount": 50})
