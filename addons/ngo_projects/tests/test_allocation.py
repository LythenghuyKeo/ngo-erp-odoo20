from unittest import TestCase

try:
    import psycopg2
except ImportError:
    psycopg2 = None
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import FundingCase


class TestAllocation(FundingCase):
    def test_association_when_valid_links_both_parents_and_uses_company_currency(self):
        allocation = self._allocation()
        self.assertEqual(allocation.state, "draft")
        self.assertEqual(allocation.company_id, self.company_a)
        self.assertEqual(allocation.currency_id, self.company_a.currency_id)
        self.assertIn(allocation, allocation.project_id.allocation_ids)
        self.assertIn(allocation, allocation.grant_id.allocation_ids)
        self.assertFalse(allocation.ever_approved)

    def test_pair_when_duplicated_even_after_cancellation_rejects_second_identity(self):
        allocation = self._allocation()
        self._as_approver(allocation).write({"decision_reason": "Funding not needed"})
        self._as_approver(allocation).action_cancel()
        err_types = (ValidationError, psycopg2.IntegrityError) if psycopg2 else (ValidationError,)
        with self.assertRaises(err_types):
            self._allocation(project=allocation.project_id, grant=allocation.grant_id)
            self.env.flush_all()

    def test_amount_when_nonpositive_or_rounds_to_zero_rejects_funding(self):
        project = self._project()
        for amount in (0, -1, 0.001):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                self._allocation(project=project, amount=amount)
        allocation = self._allocation(project=project)
        with self.assertRaises(ValidationError):
            allocation.write({"amount": -1})
        self.assertEqual(allocation.amount, 100)

    def test_window_when_reversed_missing_or_outside_either_parent_rejects_link(self):
        project = self._project(date_start="2026-02-01", date="2026-11-30")
        grant = self._grant(start_date="2026-03-01", end_date="2026-10-31")
        for values in (
            {"date_start": False},
            {"date_end": False},
            {"date_start": "2026-11-01", "date_end": "2026-04-01"},
            {"date_start": "2026-02-01", "date_end": "2026-10-31"},
            {"date_start": "2026-03-01", "date_end": "2026-11-30"},
            {"date_start": "2026-01-01", "date_end": "2026-10-31"},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self._allocation(project=project, grant=grant, **values)
        allocation = self._allocation(
            project=project, grant=grant, date_start="2026-03-01", date_end="2026-10-31"
        )
        self.assertEqual(allocation.date_start, grant.start_date)
        self.assertEqual(allocation.date_end, grant.end_date)

    def test_company_when_actor_can_access_both_still_rejects_cross_company_pair(self):
        project = self._project(manager=self.preparer_approver)
        grant = self._grant(company=self.company_b)
        model = self.env["ngo.project.grant.allocation"].with_user(self.preparer_approver)
        model = model.with_context(allowed_company_ids=[self.company_a.id, self.company_b.id])
        with self.assertRaises(ValidationError):
            model.create(
                {
                    "project_id": project.id,
                    "grant_id": grant.id,
                    "amount": 100,
                    "date_start": "2026-02-01",
                    "date_end": "2026-11-30",
                }
            )

    def test_currency_when_award_differs_from_project_rejects_even_draft_allocation(self):
        project = self._project()
        currency = self.env.ref("base.EUR")
        if currency == self.company_a.currency_id:
            currency = self.env.ref("base.USD")
        currency.active = True
        grant = self._grant(currency_id=currency.id)
        with self.assertRaises(ValidationError):
            self._allocation(project=project, grant=grant)

    def test_parent_when_not_ngo_or_missing_dates_rejects_association(self):
        ordinary = self.env["project.project"].create({"name": "Ordinary project"})
        with self.assertRaises((ValidationError, AccessError)):
            self._allocation(project=ordinary, user=self.manager)
        project = self._project(date_start=False, date=False)
        with self.assertRaises(ValidationError):
            self._allocation(project=project)

    def test_approval_when_authorized_records_actor_time_and_retains_event_on_reapproval(self):
        allocation = self._allocation()
        approved = self._as_approver(allocation)
        before = fields.Datetime.now()
        approved.action_approve()
        self.assertEqual(allocation.state, "approved")
        self.assertEqual(allocation.approved_by, self.approver)
        self.assertGreaterEqual(allocation.approved_on, before)
        self.assertTrue(allocation.ever_approved)
        first = allocation.event_ids
        self.assertEqual(len(first), 1)
        self.assertEqual(first.action, "approve")
        self.assertEqual(first.actor_id, self.approver)
        self.assertEqual(first.amount, 100)
        approved.write({"decision_reason": "Amend the unused funding ceiling"})
        approved.action_return_to_draft()
        self.assertEqual(allocation.state, "draft")
        self.assertFalse(allocation.decision_reason)
        approved.write({"amount": 200})
        approved.action_approve()
        allocation.invalidate_recordset()
        self.assertEqual(allocation.state, "approved")
        self.assertEqual(len(allocation.event_ids), 3)
        self.assertEqual(first.amount, 100)
        self.assertEqual(
            sorted(allocation.event_ids.mapped("action")), ["approve", "approve", "return"]
        )
        self.assertEqual(
            allocation.event_ids.filtered(lambda e: e.action == "return").reason,
            "Amend the unused funding ceiling",
        )
        self.assertEqual(allocation.project_id.ngo_funded_amount, 200)
        self.assertEqual(allocation.grant_id.ngo_allocated_amount, 200)

    def test_self_approval_when_preparer_also_has_funding_role_is_allowed(self):
        project = self._project(manager=self.preparer_approver)
        allocation = self._allocation(project=project, user=self.preparer_approver)
        allocation.action_approve()
        self.assertFalse(allocation.env.su)
        self.assertEqual(allocation.approved_by, self.preparer_approver)

    def test_decisions_when_reason_missing_or_state_invalid_reject_without_changes(self):
        allocation = self._allocation()
        approved = self._as_approver(allocation)
        with self.assertRaises(ValidationError):
            approved.action_cancel()
        with self.assertRaises(UserError):
            approved.action_return_to_draft()
        approved.action_approve()
        with self.assertRaises(UserError):
            approved.action_approve()
        approved.write({"decision_reason": "   "})
        with self.assertRaises(ValidationError):
            approved.action_cancel()
        self.assertEqual(allocation.state, "approved")

    def test_cancellation_when_returned_preserves_identity_and_decision_history(self):
        allocation = self._allocation()
        approved = self._as_approver(allocation)
        approved.write({"decision_reason": "Withdraw unused draft allocation"})
        approved.action_cancel()
        self.assertEqual(allocation.state, "cancelled")
        self.assertFalse(allocation.ever_approved)
        approved.write({"decision_reason": "Prepare revised draft"})
        approved.action_return_to_draft()
        self.assertEqual(allocation.state, "draft")
        self.assertEqual(sorted(allocation.event_ids.mapped("action")), ["cancel", "return"])
        with self.assertRaises((UserError, AccessError)):
            allocation.unlink()
        self.assertTrue(allocation.exists())

    def test_approved_terms_when_written_directly_reject_until_authorized_return(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        for values in ({"amount": 200}, {"date_start": "2026-03-01"}):
            with self.subTest(values=values), self.assertRaises(UserError):
                self._as_approver(allocation).write(values)
        approved = self._as_approver(allocation)
        approved.write({"decision_reason": "Finance amendment"})
        approved.action_return_to_draft()
        with self.assertRaises(AccessError):
            allocation.write({"amount": 200})
        approved.write({"amount": 200})
        self.assertEqual(allocation.amount, 200)

    def test_capacity_when_exact_total_or_over_limit_checks_both_parents(self):
        grant = self._grant(amount=100)
        project = self._project(budget=100)
        exact = self._allocation(grant=grant, project=project, amount=100)
        self._as_approver(exact).action_approve()
        other = self._allocation(grant=grant, project=self._project(code="OTHER"), amount=0.01)
        with self.assertRaises(ValidationError):
            self._as_approver(other).action_approve()
        self.assertEqual(other.state, "draft")
        second_grant = self._grant(amount=100)
        project_excess = self._allocation(grant=second_grant, project=project, amount=0.01)
        with self.assertRaises(ValidationError):
            self._as_approver(project_excess).action_approve()
        self.assertEqual(project.ngo_funded_amount, 100)
        self.assertEqual(grant.with_user(self.viewer).ngo_allocated_amount, 100)

    def test_cofunding_when_two_grants_and_two_projects_stays_traceable_within_ceilings(self):
        first_grant, second_grant = self._grant(amount=100), self._grant(amount=100)
        first_project, second_project = (
            self._project(budget=100),
            self._project(code="SECOND", budget=100),
        )
        allocations = (
            self._allocation(grant=first_grant, project=first_project, amount=50)
            | self._allocation(grant=second_grant, project=first_project, amount=50)
            | self._allocation(grant=first_grant, project=second_project, amount=50)
        )
        self._as_approver(allocations).action_approve()
        self.assertEqual(first_project.ngo_funded_amount, 100)
        self.assertEqual(second_project.ngo_funded_amount, 50)
        self.assertEqual(first_grant.with_user(self.viewer).ngo_allocated_amount, 100)
        self.assertEqual(second_grant.with_user(self.viewer).ngo_allocated_amount, 50)

    def test_batch_when_later_approval_exceeds_capacity_keeps_every_row_draft(self):
        grant = self._grant(amount=100)
        allocations = self._allocation(grant=grant, amount=60) | self._allocation(
            grant=grant, project=self._project(code="SECOND"), amount=60
        )
        with TestCase.assertRaises(self, ValidationError):
            self._as_approver(allocations).action_approve()
        allocations.invalidate_recordset()
        self.assertEqual(allocations.mapped("state"), ["draft", "draft"])
        self.assertFalse(allocations.event_ids)

    def test_parent_changes_when_invalidating_retained_allocations_reject_without_loss(self):
        project = self._project()
        allocation = self._allocation(project=project, amount=800)
        self._as_approver(allocation).action_approve()
        for values in (
            {"ngo_budget_amount": 799},
            {"date_start": "2026-03-01"},
            {"date": "2026-10-01"},
        ):
            with self.subTest(values=values), self.assertRaises((ValidationError, UserError)):
                project.write(values)
        self.assertEqual(project.ngo_budget_amount, 1000)
        self.assertEqual(allocation.state, "approved")
        self.assertEqual(project.ngo_funded_amount, 800)

    def test_approval_when_grant_not_active_or_project_archived_rejects_new_funding(self):
        project = self._project()
        allocation = self._allocation(project=project, grant=self._grant(active=False))
        with self.assertRaises(UserError):
            self._as_approver(allocation).action_approve()
        allocation = self._allocation(project=project)
        project.action_archive()
        with self.assertRaises(UserError):
            self._as_approver(allocation).action_approve()
        self.assertEqual(allocation.state, "draft")

    def test_closure_when_grant_has_approved_funding_retains_allocation_and_totals(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        allocation.grant_id.with_user(self.grant_manager).action_close()
        self.assertEqual(allocation.state, "approved")
        self.assertEqual(allocation.grant_id.ngo_allocated_amount, 100)
        self.assertEqual(allocation.project_id.ngo_funded_amount, 100)

    def test_unlink_when_never_decided_draft_deletes_only_unused_association(self):
        allocation = self._allocation()
        project, grant = allocation.project_id, allocation.grant_id
        allocation.unlink()
        self.assertFalse(allocation.exists())
        self.assertTrue(project.exists() and grant.exists())
