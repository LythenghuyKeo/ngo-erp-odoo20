"""Actual donor receipts: distinct from plans, idempotent, reversible, budget-neutral."""

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user

from .common import FundingCase


class TestFundingReceipt(FundingCase):
    def _receipt_env(self, user=None, company=None):
        return self._model(
            "ngo.funding.receipt", user or self.grant_manager, company or self.company_a
        )

    def _schedule_env(self, user=None, company=None):
        return self._model(
            "ngo.funding.schedule", user or self.grant_manager, company or self.company_a
        )

    def _record(self, grant=None, **overrides):
        grant = grant or self._grant()
        values = {
            "grant_id": grant.id,
            "amount": 500,
            "receipt_date": "2026-03-15",
            "external_reference": "WIRE-001",
        }
        values.update(overrides)
        return self._receipt_env().create(values)

    def test_receipt_when_recorded_is_received_and_distinct_from_schedule(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 500, "due_date": "2026-03-31"}
        )
        receipt = self._record(grant=grant, schedule_id=schedule.id)
        self.assertEqual(receipt.state, "received")
        self.assertEqual(receipt.schedule_id, schedule)
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_expected_total, 500)
        self.assertEqual(grant.funding_received_total, 500)
        self.assertEqual(grant.funding_outstanding, grant.amount - 500)

    def test_receipt_when_grant_submitted_allows_recording(self):
        grant = self._model("ngo.grant", self.grant_manager, self.company_a).create(
            {
                "name": "Submitted Grant",
                "donor_id": self.donor.id,
                "amount": 1000,
                "company_id": self.company_a.id,
                "currency_id": self.company_a.currency_id.id,
                "agreement_reference": "SUB-AWARD",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )
        grant.action_submit()
        receipt = self._record(grant=grant)
        self.assertEqual(receipt.state, "received")

    def test_receipt_when_grant_is_draft_rejects(self):
        grant = self._grant(active=False)
        with self.assertRaises(ValidationError):
            self._record(grant=grant)

    def test_receipt_when_same_reference_retried_returns_existing(self):
        grant = self._grant()
        first = self._record(grant=grant)
        again = self._receipt_env().create(
            {
                "grant_id": grant.id,
                "amount": 500,
                "receipt_date": "2026-03-15",
                "external_reference": "WIRE-001",
            }
        )
        self.assertEqual(again, first)
        self.assertEqual(self._receipt_env().search_count([("grant_id", "=", grant.id)]), 1)
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_received_total, 500)

    def test_receipt_when_reference_differs_only_by_case_retry_returns_existing(self):
        grant = self._grant()
        first = self._record(grant=grant, external_reference="Wire-001")
        again = self._receipt_env().create(
            {
                "grant_id": grant.id,
                "amount": 500,
                "receipt_date": "2026-03-15",
                "external_reference": "WIRE-001",
            }
        )
        self.assertEqual(again, first)

    def test_receipt_when_reference_reused_with_different_data_rejects(self):
        grant = self._grant()
        self._record(grant=grant)
        with self.assertRaises(ValidationError):
            self._receipt_env().create(
                {
                    "grant_id": grant.id,
                    "amount": 999,
                    "receipt_date": "2026-04-01",
                    "external_reference": "WIRE-001",
                }
            )

    def test_receipt_when_reference_blank_allows_multiple(self):
        grant = self._grant()
        first = self._receipt_env().create(
            {"grant_id": grant.id, "amount": 100, "receipt_date": "2026-03-01"}
        )
        second = self._receipt_env().create(
            {"grant_id": grant.id, "amount": 100, "receipt_date": "2026-03-01"}
        )
        self.assertNotEqual(first, second)

    def test_receipt_when_reversed_nets_out_of_received_total(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        receipt.action_reverse(reason="Bank returned the funds")
        self.assertEqual(receipt.state, "reversed")
        reversal = self._receipt_env().search([("reversal_of_id", "=", receipt.id)])
        self.assertEqual(len(reversal), 1)
        self.assertEqual(reversal.state, "reversed")
        self.assertEqual(reversal.reason, "Bank returned the funds")
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_received_total, 0)

    def test_receipt_when_reference_recorded_again_after_reversal_succeeds(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        receipt.action_reverse(reason="Correction")
        fresh = self._record(grant=grant)
        self.assertNotEqual(fresh, receipt)
        self.assertEqual(fresh.state, "received")
        grant.invalidate_recordset()
        self.assertEqual(grant.funding_received_total, 500)

    def test_receipt_when_reverse_without_reason_rejects_without_change(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        with self.assertRaises(UserError):
            receipt.action_reverse(reason="  ")
        self.assertEqual(receipt.state, "received")

    def test_receipt_when_amount_not_positive_rejects(self):
        grant = self._grant()
        for amount in (0, -10):
            with self.subTest(amount=amount), self.env.cr.savepoint():
                with self.assertRaises(ValidationError):
                    self._receipt_env().create(
                        {"grant_id": grant.id, "amount": amount, "receipt_date": "2026-03-01"}
                    )

    def test_receipt_when_non_manager_records_denies(self):
        grant = self._grant()
        with self.assertRaises(AccessError):
            self._receipt_env(self.manager).create(
                {"grant_id": grant.id, "amount": 100, "receipt_date": "2026-03-01"}
            )

    def test_receipt_when_non_manager_reverses_denies_without_change(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        with self.assertRaises(AccessError):
            receipt.with_user(self.manager).action_reverse(reason="unauthorized")
        self.assertEqual(receipt.state, "received")

    def test_receipt_when_immutable_fields_written_rejects(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        for vals in ({"amount": 1}, {"state": "reversed"}, {"external_reference": "OTHER"}):
            with self.subTest(vals=vals), self.env.cr.savepoint():
                with self.assertRaises(UserError):
                    receipt.write(vals)

    def test_receipt_when_deleted_or_copied_denies(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        with self.assertRaises(AccessError):
            receipt.unlink()
        with self.assertRaises(UserError):
            receipt.copy()

    def test_receipt_when_recorded_in_other_company_is_isolated(self):
        grant = self._grant()
        receipt = self._record(grant=grant)
        other = self._receipt_env(self.grant_manager, self.company_b)
        self.assertFalse(other.search([("id", "=", receipt.id)]))

    def test_receipt_when_linked_to_cancelled_schedule_rejects(self):
        grant = self._grant()
        schedule = self._schedule_env().create(
            {"grant_id": grant.id, "amount": 500, "due_date": "2026-03-31"}
        )
        schedule.action_cancel(reason="No longer expected")
        with self.assertRaises(ValidationError):
            self._record(grant=grant, schedule_id=schedule.id)

    def test_receipt_when_grant_viewer_reads_totals_but_cannot_record(self):
        viewer = new_test_user(
            self.env,
            login="ngo19_grant_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
            company_id=self.company_a.id,
            company_ids=[(6, 0, [self.company_a.id])],
        )
        grant = self._grant()
        self._record(grant=grant)
        grant_as_viewer = grant.with_user(viewer)
        grant_as_viewer.invalidate_recordset()
        self.assertEqual(grant_as_viewer.funding_received_total, 500)
        self.assertEqual(len(grant_as_viewer.receipt_ids), 1)
        with self.assertRaises(AccessError):
            self._receipt_env(viewer).create(
                {"grant_id": grant.id, "amount": 50, "receipt_date": "2026-05-01"}
            )

    def test_receipt_when_recorded_does_not_change_allocation_capacity(self):
        allocation = self._allocation(amount=200)
        grant = allocation.grant_id
        self._as_approver(allocation).action_approve()
        grant.invalidate_recordset()
        remaining_before = grant.ngo_remaining_amount
        self._record(grant=grant, amount=150)
        grant.invalidate_recordset()
        self.assertEqual(grant.ngo_remaining_amount, remaining_before)
        self.assertEqual(grant.funding_received_total, 150)
