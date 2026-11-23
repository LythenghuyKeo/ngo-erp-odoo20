"""Planned donor funding installments: distinct from cash, manager-gated, isolated."""

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user

from .common import FundingCase


class TestFundingSchedule(FundingCase):
    def _schedule_env(self, user=None, company=None):
        return self._model(
            "ngo.funding.schedule", user or self.grant_manager, company or self.company_a
        )

    def _bare_grant(self, **overrides):
        """A grant without agreement terms, for gating checks."""
        values = {
            "name": "No Terms Grant",
            "donor_id": self.donor.id,
            "amount": 1000,
            "company_id": self.company_a.id,
            "currency_id": self.company_a.currency_id.id,
        }
        values.update(overrides)
        return self._model("ngo.grant", self.grant_manager, self.company_a).create(values)

    def test_schedule_when_manager_plans_installment_records_expected_only(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "label": "Q1", "amount": 300, "due_date": "2026-03-31"}
        )
        self.assertEqual(schedule.state, "planned")
        self.assertEqual(schedule.company_id, self.company_a)
        self.assertEqual(schedule.currency_id, grant.currency_id)
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_expected_total, 300)
        self.assertEqual(grant.funding_received_total, 0)

    def test_schedule_when_grant_lacks_agreement_terms_rejects(self):
        grant = self._bare_grant()
        with self.assertRaises(ValidationError):
            self._schedule_env().create(
                {"grant_id": grant.id, "amount": 100, "due_date": "2026-03-31"}
            )

    def test_schedule_when_non_manager_creates_denies(self):
        grant = self._grant()
        with self.assertRaises(AccessError):
            self._schedule_env(self.manager).create(
                {"grant_id": grant.id, "amount": 100, "due_date": "2026-03-31"}
            )

    def test_schedule_when_amount_not_positive_rejects(self):
        grant = self._grant()
        for amount in (0, -5):
            with self.subTest(amount=amount), self.env.cr.savepoint():
                with self.assertRaises(ValidationError):
                    self._schedule_env().create(
                        {"grant_id": grant.id, "amount": amount, "due_date": "2026-03-31"}
                    )

    def test_schedule_when_cancelled_keeps_row_and_drops_from_expected(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 300, "due_date": "2026-03-31"}
        )
        schedule.action_cancel(reason="Donor rescheduled the installment")
        self.assertEqual(schedule.state, "cancelled")
        self.assertEqual(schedule.cancel_reason, "Donor rescheduled the installment")
        self.assertTrue(schedule.exists())
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_expected_total, 0)

    def test_schedule_when_cancel_without_reason_rejects_without_change(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 300, "due_date": "2026-03-31"}
        )
        with self.assertRaises(UserError):
            schedule.action_cancel(reason="   ")
        self.assertEqual(schedule.state, "planned")

    def test_schedule_when_manager_deletes_denies_retaining_history(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 300, "due_date": "2026-03-31"}
        )
        with self.assertRaises(AccessError):
            schedule.unlink()

    def test_schedule_when_grant_viewer_reads_but_cannot_plan(self):
        viewer = new_test_user(
            self.env,
            login="ngo19_schedule_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
            company_id=self.company_a.id,
            company_ids=[(6, 0, [self.company_a.id])],
        )
        grant = self._grant()
        self._schedule_env().create({"grant_id": grant.id, "amount": 300, "due_date": "2026-03-31"})
        grant_as_viewer = grant.with_user(viewer)
        grant_as_viewer.invalidate_recordset()
        self.assertEqual(grant_as_viewer.funding_expected_total, 300)
        self.assertEqual(len(grant_as_viewer.schedule_ids), 1)
        with self.assertRaises(AccessError):
            self._schedule_env(viewer).create(
                {"grant_id": grant.id, "amount": 100, "due_date": "2026-06-30"}
            )

    def test_schedule_when_recorded_in_other_company_is_isolated(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 300, "due_date": "2026-03-31"}
        )
        other = self._schedule_env(self.grant_manager, self.company_b)
        self.assertFalse(other.search([("id", "=", schedule.id)]))
