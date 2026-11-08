from unittest import TestCase

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, new_test_user


class TestGrantPermissions(TransactionCase):
    """Exercise the grant authorization boundary through real non-admin users."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grants = cls.env["ngo.grant"]
        cls.donor = cls.env["res.partner"].create(
            {"name": "Permission Test Donor", "is_donor": True}
        )
        cls.viewer = new_test_user(
            cls.env,
            login="permission_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
        )
        cls.approver = new_test_user(
            cls.env,
            login="test_grant_permissions_approver",
            groups="ngo_grants.group_grant_approver",
        )
        cls.manager = new_test_user(
            cls.env,
            login="permission_manager",
            groups="base.group_user,ngo_grants.group_grant_manager",
        )
        cls.no_role = new_test_user(cls.env, login="permission_no_role", groups="base.group_user")
        cls.snapshot_fields = [
            "name",
            "donor_id",
            "amount",
            "currency_id",
            "start_date",
            "end_date",
            "state",
            "agreement_reference",
            "funding_terms",
            "reporting_frequency",
        ]

    def _create_grant(self, state="draft"):
        grant = self.grants.with_user(self.manager).create(
            {
                "name": "Permission Test Grant",
                "donor_id": self.donor.id,
                "amount": 100,
                "state": "draft",
                "agreement_reference": "PERMISSION-AWARD",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )

        if state != "draft":
            grant.action_submit()
        if state in {"active", "closed"}:
            grant.with_user(self.approver).action_approve()
        if state == "closed":
            grant.action_close()
        return grant

    def _assert_denied_without_changes(self, operation):
        before = self.grants.search([]).read(self.snapshot_fields)
        with self.env.cr.savepoint():
            # Odoo's assertRaises rolls back automatically. Inspect the data before any
            # rollback so a partial mutation followed by AccessError cannot pass unnoticed.
            with TestCase.assertRaises(self, AccessError):
                operation()
            self.grants.invalidate_model()
            self.assertEqual(self.grants.search([]).read(self.snapshot_fields), before)

    def test_users_when_switching_roles_are_non_admin_and_have_expected_groups(self):
        for user, viewer, manager in (
            (self.viewer, True, False),
            (self.manager, True, True),
            (self.no_role, False, False),
        ):
            with self.subTest(user=user.login):
                grants = self.grants.with_user(user)
                self.assertFalse(grants.env.su)
                self.assertFalse(user.has_group("base.group_system"))
                self.assertEqual(user.has_group("ngo_grants.group_grant_viewer"), viewer)
                self.assertEqual(user.has_group("ngo_grants.group_grant_manager"), manager)

    def test_grant_when_viewer_reads_each_state_returns_data(self):
        for state in ("draft", "submitted", "active", "closed"):
            grant = self._create_grant(state)
            with self.subTest(state=state):
                grant.invalidate_recordset()
                self.assertEqual(
                    grant.with_user(self.viewer).read(self.snapshot_fields),
                    grant.read(self.snapshot_fields),
                )

    def test_grant_when_no_role_reads_or_searches_denies_access(self):
        grant = self._create_grant().with_user(self.no_role)
        self._assert_denied_without_changes(lambda: grant.read(self.snapshot_fields))
        self._assert_denied_without_changes(lambda: self.grants.with_user(self.no_role).search([]))

    def test_grant_when_viewer_or_no_role_creates_denies_without_inserting(self):
        for user in (self.viewer, self.no_role):
            with self.subTest(user=user.login):
                self._assert_denied_without_changes(
                    lambda: self.grants.with_user(user).create(
                        {"name": "Denied Grant", "donor_id": self.donor.id, "amount": 50}
                    )
                )

    def test_grant_when_viewer_or_no_role_writes_denies_without_changes(self):
        grant = self._create_grant()
        for user in (self.viewer, self.no_role):
            for values in ({"name": "Denied Rename", "amount": 200}, {"state": "active"}):
                with self.subTest(user=user.login, values=values):
                    self._assert_denied_without_changes(lambda: grant.with_user(user).write(values))

    def test_grant_when_any_role_unlinks_each_state_denies_without_deleting(self):
        for state in ("draft", "submitted", "active", "closed"):
            grant = self._create_grant(state)
            for user in (self.viewer, self.manager, self.no_role):
                with self.subTest(state=state, user=user.login):
                    self._assert_denied_without_changes(grant.with_user(user).unlink)

    def test_grant_when_viewer_or_no_role_calls_actions_denies_without_changes(self):
        for state in ("draft", "submitted", "active", "closed"):
            grant = self._create_grant(state)
            for user in (self.viewer, self.no_role):
                for action in (
                    "action_submit",
                    "action_approve",
                    "action_return",
                    "action_activate",
                    "action_close",
                ):
                    with self.subTest(state=state, user=user.login, action=action):
                        self._assert_denied_without_changes(getattr(grant.with_user(user), action))

    def test_grants_when_viewer_or_no_role_calls_batch_actions_denies_without_changes(self):
        for action, state in (
            ("action_submit", "draft"),
            ("action_approve", "submitted"),
            ("action_return", "submitted"),
            ("action_close", "active"),
        ):
            grants = self._create_grant(state) | self._create_grant(state)
            for user in (self.viewer, self.no_role):
                with self.subTest(user=user.login, action=action):
                    self._assert_denied_without_changes(getattr(grants.with_user(user), action))

    def test_grant_when_manager_creates_reads_edits_and_transitions_succeeds(self):
        grant = self._create_grant()
        self.assertEqual(grant.read(["state"])[0]["state"], "draft")
        grant.write({"name": "Updated Grant", "amount": 250})
        grant.invalidate_recordset()
        self.assertEqual((grant.name, grant.amount), ("Updated Grant", 250))
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self.assertEqual(grant.state, "active")
        grant.action_close()
        self.assertEqual(grant.state, "closed")

    def test_grant_when_manager_requests_invalid_transition_rejects_without_changes(self):
        for state, action in (
            ("draft", "action_close"),
            ("active", "action_submit"),
            ("closed", "action_submit"),
            ("closed", "action_close"),
        ):
            grant = self._create_grant(state)
            with self.subTest(state=state, action=action), self.env.cr.savepoint():
                with TestCase.assertRaises(self, UserError):
                    getattr(grant, action)()
                grant.invalidate_recordset()
                self.assertEqual(grant.state, state)
