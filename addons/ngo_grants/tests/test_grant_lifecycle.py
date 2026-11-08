"""Approval authority, state integrity and provenance at the ORM boundary."""

import importlib.util
from pathlib import Path
from unittest import TestCase

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user

from ..domain.grant_rules import next_grant_state
from ..models.grant import AUDIT_FIELDS, REVIEWED_FIELDS, NgoGrant


def run_migration(cr):
    path = Path(__file__).resolve().parents[1] / "migrations/20.0.1.3.0/post-migrate.py"
    spec = importlib.util.spec_from_file_location("grant_approval_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.migrate(cr, "20.0.1.2.0")


class TestGrantLifecycle(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.donor = cls.env["res.partner"].create({"name": "Lifecycle Donor", "is_donor": True})
        for role in ("manager", "approver", "viewer"):
            setattr(
                cls,
                role,
                new_test_user(
                    cls.env, login=f"lifecycle_{role}", groups=f"ngo_grants.group_grant_{role}"
                ),
            )
        cls.outsider = new_test_user(cls.env, login="lifecycle_outsider", groups="base.group_user")

    def _values(self, **overrides):
        return {
            "name": "Lifecycle Grant",
            "donor_id": self.donor.id,
            "amount": 100,
            "agreement_reference": "LIFECYCLE-1",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            **overrides,
        }

    def _grant(self, state="draft", user=None):
        grant = self.env["ngo.grant"].with_user(user or self.manager).create(self._values())
        if state != "draft":
            grant.action_submit()
        if state in {"active", "closed"}:
            grant.with_user(self.approver).action_approve()
        if state == "closed":
            grant.action_close()
        return grant

    def _snapshot(self, grants):
        return grants.read(["state", "amount", *sorted(AUDIT_FIELDS)])

    def test_transitions_when_all_state_action_pairs_checked_match_matrix(self):
        expected = {
            ("draft", "submit"): "submitted",
            ("submitted", "approve"): "active",
            ("submitted", "return"): "draft",
            ("active", "close"): "closed",
        }
        for state in ("draft", "submitted", "active", "closed", "unknown"):
            for action in ("submit", "approve", "return", "close", "activate", "unknown"):
                with self.subTest(state=state, action=action):
                    if (state, action) in expected:
                        self.assertEqual(next_grant_state(state, action), expected[state, action])
                    else:
                        with self.assertRaises(ValueError):
                            next_grant_state(state, action)

    def test_actions_when_authorized_record_actual_actor_and_time(self):
        grant = self._grant()
        for user, action, state, prefix in (
            (self.manager, "submit", "submitted", "submitted"),
            (self.approver, "return", "draft", "returned"),
            (self.manager, "submit", "submitted", "submitted"),
            (self.approver, "approve", "active", "approved"),
            (self.manager, "close", "closed", "closed"),
        ):
            before = fields.Datetime.now()
            getattr(grant.with_user(user), f"action_{action}")()
            self.assertEqual(grant.state, state)
            self.assertEqual(grant[f"{prefix}_by"], user)
            self.assertGreaterEqual(grant[f"{prefix}_on"], before)
            self.assertLessEqual(grant[f"{prefix}_on"], fields.Datetime.now())
        self.assertEqual(grant.returned_by, self.approver)
        self.assertEqual(grant.approved_by, self.approver)
        self.assertFalse(grant.legacy_approval)

    def test_approval_when_actor_also_submitted_allows_self_approval(self):
        grant = self._grant(user=self.approver)
        self.assertFalse(grant.env.su)
        self.assertFalse(self.manager.has_group("ngo_grants.group_grant_approver"))
        grant.action_submit()
        grant.action_approve()
        self.assertEqual(grant.submitted_by, grant.approved_by)
        self.assertEqual(grant.state, "active")

    def test_actions_when_viewer_or_outsider_calls_any_state_denies_without_changes(self):
        for state in ("draft", "submitted", "active", "closed"):
            grant = self._grant(state)
            for user in (self.viewer, self.outsider):
                self.assertFalse(grant.with_user(user).env.su)
                for action in ("submit", "approve", "return", "close", "activate"):
                    before = self._snapshot(grant)
                    with self.subTest(state=state, user=user.login, action=action):
                        with TestCase.assertRaises(self, AccessError):
                            getattr(grant.with_user(user), f"action_{action}")()
                        self.assertEqual(self._snapshot(grant), before)

    def test_decisions_when_manager_lacks_approver_role_denies_without_changes(self):
        grant = self._grant("submitted")
        before = self._snapshot(grant)
        for action in ("approve", "return", "activate"):
            with TestCase.assertRaises(self, AccessError):
                getattr(grant, f"action_{action}")()
            self.assertEqual(self._snapshot(grant), before)

    def test_actions_when_invalid_state_rejects_without_changes(self):
        valid = {
            ("draft", "submit"),
            ("submitted", "approve"),
            ("submitted", "return"),
            ("active", "close"),
            ("submitted", "activate"),
        }
        for state in ("draft", "submitted", "active", "closed"):
            grant = self._grant(state).with_user(self.approver)
            before = self._snapshot(grant)
            for action in ("submit", "approve", "return", "close", "activate"):
                if (state, action) not in valid:
                    with self.subTest(state=state, action=action):
                        with TestCase.assertRaises(self, UserError):
                            getattr(grant, f"action_{action}")()
                        self.assertEqual(self._snapshot(grant), before)

    def test_state_when_created_written_or_defaulted_cannot_bypass_approval(self):
        model = self.env["ngo.grant"].with_user(self.approver)
        grant = self._grant()
        for state in ("submitted", "active", "closed"):
            with self.subTest(state=state), self.assertRaises(UserError):
                model.create(self._values(state=state))
            with self.subTest(state=state), self.assertRaises(UserError):
                model.with_context(default_state=state).create(self._values())
        for state in ("draft", "submitted", "active", "closed"):
            with self.subTest(state=state), TestCase.assertRaises(self, UserError):
                grant.with_context(allow_state_write=True, grant_approval=True).write(
                    {"state": state}
                )
            self.assertEqual(grant.state, "draft")
        with self.assertRaises(UserError):
            model.create([self._values(), self._values(state="active")])

    def test_audit_when_client_sets_values_or_defaults_cannot_forge_provenance(self):
        model = self.env["ngo.grant"].with_user(self.approver)
        grant = self._grant()
        for field in AUDIT_FIELDS:
            value = (
                self.approver.id
                if field.endswith("_by")
                else (fields.Datetime.now() if field.endswith("_on") else True)
            )
            with self.subTest(field=field), self.assertRaises(AccessError):
                model.create(self._values(**{field: value}))
            with self.subTest(field=field), TestCase.assertRaises(self, AccessError):
                grant.write({field: value})
            created = model.with_context(**{f"default_{field}": value}).create(self._values())
            self.assertFalse(created[field])

    def test_reviewed_terms_when_not_draft_rejects_edits_until_returned(self):
        for state in ("submitted", "active", "closed"):
            grant = self._grant(state)
            for field in REVIEWED_FIELDS:
                with self.subTest(state=state, field=field), self.assertRaises(UserError):
                    grant.write({field: grant[field].id if field.endswith("_id") else grant[field]})
            grant.write({"name": "Renamed"})
        grant = self._grant("submitted")
        grant.with_user(self.approver).action_return()
        grant.write({"amount": 200, "agreement_reference": "AMENDED"})
        grant.action_submit()
        grant.with_user(self.approver).action_activate()
        self.assertEqual((grant.state, grant.amount), ("active", 200))

    def test_batch_when_one_transition_invalid_keeps_all_rows_unchanged(self):
        for action, valid, invalid in (
            ("submit", "draft", "submitted"),
            ("approve", "submitted", "draft"),
            ("return", "submitted", "active"),
            ("close", "active", "closed"),
        ):
            grants = (self._grant(valid) | self._grant(invalid)).with_user(self.approver)
            before = self._snapshot(grants)
            with self.subTest(action=action), TestCase.assertRaises(self, UserError):
                getattr(grants, f"action_{action}")()
            self.assertEqual(self._snapshot(grants), before)

    def test_batch_when_all_transitions_valid_updates_all_audits(self):
        grants = (self._grant() | self._grant()).with_user(self.approver)
        grants.action_submit()
        grants.action_return()
        self.assertEqual(grants.mapped("state"), ["draft", "draft"])
        grants.action_submit()
        grants.action_approve()
        self.assertEqual(grants.mapped("state"), ["active", "active"])
        self.assertTrue(all(g.approved_by == self.approver for g in grants))
        grants.action_close()
        self.assertEqual(grants.mapped("state"), ["closed", "closed"])

    def test_agreement_when_incomplete_rejects_entire_submission_batch(self):
        first = self._grant()
        incomplete = self._grant()
        incomplete.write({"agreement_reference": False})
        grants = first | incomplete
        before = self._snapshot(grants)
        with TestCase.assertRaises(self, ValidationError):
            grants.action_submit()
        self.assertEqual(self._snapshot(grants), before)

    def test_agreement_when_incomplete_at_approval_revalidates_before_decision(self):
        grant = self._grant("submitted").with_user(self.approver)
        # Simulate a pre-existing incomplete submitted row, bypassing only in fixtures.
        super(NgoGrant, grant).write({"agreement_reference": False})
        before = self._snapshot(grant)
        with TestCase.assertRaises(self, ValidationError):
            grant.action_approve()
        self.assertEqual(self._snapshot(grant), before)

    def test_migration_when_legacy_rows_exist_preserves_data_and_is_repeatable(self):
        grants = self.env["ngo.grant"]
        for state in ("draft", "active", "closed"):
            grant = self._grant()
            # Reproduce the pre-NGO-10 persisted layout; no public migration bypass.
            super(NgoGrant, grant).write(
                {
                    "state": state,
                    "agreement_reference": False,
                    "start_date": False,
                    "end_date": False,
                }
            )
            grants |= grant
        fields_to_keep = [
            "name",
            "donor_id",
            "amount",
            "currency_id",
            "state",
            "agreement_reference",
            "start_date",
            "end_date",
        ]
        before = grants.read(fields_to_keep)
        genuine = self._grant("active")
        run_migration(self.env.cr)
        run_migration(self.env.cr)
        grants.invalidate_recordset()
        genuine.invalidate_recordset()
        self.assertEqual(grants.read(fields_to_keep), before)
        self.assertFalse(genuine.legacy_approval)
        for grant in grants:
            self.assertEqual(grant.legacy_approval, grant.state != "draft")
            self.assertTrue(all(not grant[field] for field in AUDIT_FIELDS - {"legacy_approval"}))
            grant.with_user(self.manager).write({"funding_terms": "Legacy remains editable"})
        legacy_active = grants.filtered(lambda g: g.state == "active").with_user(self.manager)
        legacy_active.action_close()
        self.assertEqual(legacy_active.state, "closed")
        self.assertEqual(legacy_active.closed_by, self.manager)
        self.assertFalse(legacy_active.approved_by)
        draft = grants.filtered(lambda g: g.state == "draft").with_user(self.manager)
        with self.assertRaises(ValidationError):
            draft.action_submit()
        draft.write(
            {
                "agreement_reference": "COMPLETED",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )
        draft.action_submit()
        draft.with_user(self.approver).action_approve()
        self.assertFalse(draft.legacy_approval)

    def test_copy_when_approved_or_legacy_starts_draft_without_audit(self):
        for legacy in (False, True):
            grant = self._grant("active")
            if legacy:
                super(NgoGrant, grant).write({"legacy_approval": True})
            copied = grant.with_context(
                default_legacy_approval=True, default_approved_by=self.approver.id
            ).copy()
            self.assertEqual(copied.state, "draft")
            self.assertTrue(all(not copied[field] for field in AUDIT_FIELDS))
