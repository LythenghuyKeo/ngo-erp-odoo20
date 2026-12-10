"""Budget authority, retained decisions and real-user mutation boundaries."""

import importlib.util
from pathlib import Path

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from psycopg2 import IntegrityError

from ..models.budget import NgoBudgetLine
from .common import FundingCase


class TestBudgetLine(FundingCase):
    def setUp(self):
        super().setUp()
        self.allocation = self._allocation(amount=100)
        self._as_approver(self.allocation).action_approve()
        self.category = self._category("TRAVEL")

    def _category(self, code, company=None):
        return self.env["ngo.budget.category"].create(
            {
                "code": code,
                "name": code,
                "description": "Budget test category",
                "company_id": (company or self.company_a).id,
            }
        )

    def _line(self, amount=60, category=None, allocation=None, user=None, **values):
        allocation = allocation or self.allocation
        return self._model(
            "ngo.budget.line", user or allocation.project_id.user_id, allocation.company_id
        ).create(
            {
                "allocation_id": allocation.id,
                "category_id": (category or self.category).id,
                "amount": amount,
                **values,
            }
        )

    def _decision(self, line, method, reason=None):
        line = self._as_approver(line)
        if reason is not None:
            line.write({"decision_reason": reason})
        return getattr(line, method)()

    def test_approval_when_valid_records_evidence_and_reconciles_totals(self):
        line = self._line()
        self._decision(line, "action_approve")
        self.assertEqual(line.state, "approved")
        self.assertEqual(line.approved_by, self.approver)
        self.assertTrue(line.approved_on)
        self.assertEqual(line.event_ids.action, "approve")
        self.assertEqual(line.event_ids.amount, 60)
        self.assertEqual(self.allocation.ngo_budgeted_amount, 60)
        self.assertEqual(self.allocation.ngo_unbudgeted_amount, 40)
        self.assertEqual(self.allocation.grant_id.ngo_allocated_amount, 100)

    def test_capacity_when_exact_or_over_limit_is_atomic(self):
        one = self._line(60)
        two = self._line(40.01, self._category("SUPPLIES"))
        with self.assertRaises(ValidationError):
            self._decision(one | two, "action_approve")
        self.assertEqual((one | two).mapped("state"), ["draft", "draft"])
        self.assertFalse((one | two).event_ids)
        two.write({"amount": 40})
        self._decision(one | two, "action_approve")
        self.assertEqual(self.allocation.ngo_budgeted_amount, 100)

    def test_lifecycle_when_amended_closed_and_cancelled_retains_history(self):
        line = self._line()
        self._decision(line, "action_approve")
        with self.assertRaises(UserError):
            line.write({"amount": 50})
        self._decision(line, "action_close", "Freeze ceiling")
        self.assertEqual(self.allocation.ngo_budgeted_amount, 60)
        with self.assertRaises(UserError):
            self._decision(line, "action_return_to_draft", "Must reopen first")
        self._decision(line, "action_reopen", "Amend")
        self._decision(line, "action_return_to_draft", "Reallocate")
        self.assertEqual(self.allocation.ngo_budgeted_amount, 0)
        with self.assertRaises(AccessError):
            line.write({"amount": 50})
        self._as_approver(line).write({"amount": 50})
        self._decision(line, "action_approve")
        self._decision(line, "action_cancel", "Withdraw")
        self._decision(line, "action_return_to_draft", "Prepare again")
        self.assertEqual(len(line.event_ids), 7)
        self.assertIn(60, line.event_ids.mapped("amount"))
        with self.assertRaises(UserError):
            line.unlink()

    def test_decision_when_reason_missing_or_invalid_state_rejects_batch(self):
        line = self._line()
        with self.assertRaises(ValidationError):
            self._decision(line, "action_cancel")
        with self.assertRaises(UserError):
            self._decision(line, "action_reopen", "Invalid")
        self.assertEqual(line.state, "draft")
        self.assertFalse(line.event_ids)

    def test_parent_when_authorized_children_exist_blocks_withdrawal_and_reduction(self):
        line = self._line()
        self._decision(line, "action_approve")
        for method in ("action_return_to_draft", "action_cancel"):
            with self.assertRaises(UserError):
                self._decision(self.allocation, method, "Parent change")
        # Preflight reduction also rejects malformed legacy parent state.
        with self.assertRaises(ValidationError):
            self.allocation._check_budget_children(amount=59)
        self._decision(line, "action_cancel", "Withdraw first")
        self._decision(self.allocation, "action_return_to_draft", "Now amend")
        self._as_approver(self.allocation).write({"amount": 50})
        self.assertEqual(self.allocation.amount, 50)

    def test_amount_when_invalid_or_zero_rejects_authorization(self):
        for amount in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._line(amount)
        line = self._line(0)
        with self.assertRaises(ValidationError):
            self._decision(line, "action_approve")
        with self.assertRaises(ValidationError):
            line.write({"amount": -1})
        self.assertEqual(line.amount, 0)

    def test_security_when_unrelated_roles_mutate_or_decide_rejects(self):
        line = self._line()
        for user in (
            self.viewer,
            self.other_manager,
            self.grant_manager,
            self.employee,
            self.portal,
        ):
            record = line.with_user(user)
            with self.assertRaises(AccessError):
                record.write({"amount": 50})
            with self.assertRaises(AccessError):
                record.action_approve()
        with self.assertRaises(AccessError):
            line.action_approve()
        with self.assertRaises(AccessError):
            line.with_user(self.grant_manager).read(["amount"])
        with self.assertRaises(AccessError):
            self._line(user=self.approver)
        self.assertEqual(line.with_user(self.viewer).amount, 60)

    def test_bypass_when_fields_defaults_or_relational_commands_supplied_rejects(self):
        line = self._line()
        for values in (
            {"state": "approved"},
            {"approved_by": self.manager.id},
            {"legacy_review_required": False},
            {"company_id": self.company_b.id},
            {"allocation_id": self.allocation.id},
        ):
            with self.assertRaises((AccessError, UserError)):
                line.write(values)
        with self.assertRaises(UserError):
            self._line(category=self._category("OTHER"), state="approved")
        model = self._model("ngo.budget.line", self.manager).with_context(
            default_allocation_id=self.allocation.id,
            default_category_id=self._category("DEFAULT").id,
            default_approved_by=self.manager.id,
            default_ever_approved=True,
            default_legacy_review_required=True,
        )
        draft = model.create({"amount": 5})
        self.assertFalse(draft.approved_by)
        self.assertFalse(draft.ever_approved)
        self.assertFalse(draft.legacy_review_required)
        with self.assertRaises(UserError):
            model.with_context(default_state="approved").create({"amount": 5})
        with self.assertRaises(AccessError):
            self.allocation.write(
                {"budget_line_ids": [Command.update(line.id, {"state": "approved"})]}
            )
        with self.assertRaises(UserError):
            line.copy()

    def test_identity_when_duplicate_pair_rejects_database_insert(self):
        self._line()
        with self.assertRaises((ValidationError, IntegrityError)), self.env.cr.savepoint():
            self._line()

    def test_company_when_category_or_record_is_foreign_rejects(self):
        foreign = self._category("FOREIGN", self.company_b)
        with self.assertRaises((AccessError, ValidationError)):
            self._line(category=foreign)
        allocation_b = self._allocation(
            project=self._project(code="BUDGET-B", company=self.company_b),
            grant=self._grant(company=self.company_b),
        )
        line_b = self._line(category=foreign, allocation=allocation_b)
        with self.assertRaises(AccessError):
            line_b.with_user(self.manager).read(["amount"])
        with self.assertRaises(AccessError):
            foreign.with_user(self.manager).read(["code"])

    def test_category_when_archived_keeps_history_but_blocks_fresh_authority(self):
        line = self._line()
        self._decision(line, "action_approve")
        self.category.with_user(self.grant_manager).action_archive()
        self._decision(line, "action_close", "Historical closure")
        self.assertEqual(self.allocation.ngo_budgeted_amount, 60)
        self._decision(line, "action_reopen", "Withdraw")
        self._decision(line, "action_return_to_draft", "Change budget")
        with self.assertRaises(ValidationError):
            self._decision(line, "action_approve")
        with self.assertRaises(ValidationError):
            self._line(
                allocation=self._allocation(project=self._project(code="NEW")),
                category=self.category,
            )

    def test_audit_when_public_mutation_attempted_rejects_even_superuser(self):
        line = self._line()
        self._decision(line, "action_approve")
        event = line.sudo().event_ids
        for operation in (
            lambda: event.write({"amount": 1}),
            lambda: event.unlink(),
            lambda: self.env["ngo.budget.event"].create({}),
        ):
            with self.assertRaises(AccessError):
                operation()

    def test_legacy_when_migrated_preserves_ceiling_requires_review_and_allows_withdrawal(self):
        line = self._line()
        super(NgoBudgetLine, line.sudo()).write({"state": "closed"})
        migration = Path(__file__).parents[1] / "migrations/20.0.1.2.0/post-migrate.py"
        spec = importlib.util.spec_from_file_location("ngo17_post", migration)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, "20.0.1.1.0")
        self.assertTrue(line.legacy_review_required)
        self.assertFalse(line.approved_by)
        self.assertEqual(self.allocation.ngo_budgeted_amount, 60)
        with self.assertRaises(UserError):
            self._decision(line, "action_reopen", "Unverified")
        self._decision(line, "action_review_legacy", "Reviewed current authority")
        self.assertFalse(line.legacy_review_required)
        self.assertEqual(line.state, "closed")
        self.assertTrue(line.event_ids.was_legacy)
        self.assertEqual(line.event_ids.old_state, "closed")
        self.assertEqual(line.approved_by, self.approver)

    def test_legacy_when_over_capacity_can_withdraw_without_fabricating_approval(self):
        line = self._line(101)
        super(NgoBudgetLine, line.sudo()).write(
            {
                "state": "closed",
                "legacy_review_required": True,
                "ever_approved": True,
            }
        )
        with self.assertRaises(ValidationError):
            self._decision(line, "action_review_legacy", "Review")
        self.assertTrue(line.legacy_review_required)
        self.assertFalse(line.event_ids)
        self._decision(line, "action_return_to_draft", "Withdraw excessive legacy authority")
        self.assertEqual(line.state, "draft")
        self.assertFalse(line.approved_by)
        self.assertTrue(line.event_ids.was_legacy)

    def test_approval_when_allocation_not_approved_rejects(self):
        self._decision(self.allocation, "action_return_to_draft", "Prepare")
        line = self._line()
        with self.assertRaises(UserError):
            self._decision(line, "action_approve")

    def test_cofunding_when_two_allocations_budgeted_keeps_ceilings_separate(self):
        first = self._line(60)
        second_allocation = self._allocation(
            grant=self.allocation.grant_id, project=self._project(code="SECOND"), amount=100
        )
        self._as_approver(second_allocation).action_approve()
        second = self._line(100, allocation=second_allocation)
        self._decision(first | second, "action_approve")
        self.assertEqual(self.allocation.ngo_budgeted_amount, 60)
        self.assertEqual(second_allocation.ngo_budgeted_amount, 100)
        self.assertEqual(self.allocation.grant_id.ngo_allocated_amount, 200)

    def test_self_approval_when_preparer_has_both_roles_is_allowed(self):
        project = self._project(code="SELF", manager=self.preparer_approver)
        allocation = self._allocation(project=project)
        allocation.with_user(self.preparer_approver).action_approve()
        line = self._line(allocation=allocation, user=self.preparer_approver)
        line.action_approve()
        self.assertEqual(line.approved_by, self.preparer_approver)

    def test_deletion_when_never_decided_draft_removes_only_unused_line(self):
        line = self._line()
        line.unlink()
        self.assertFalse(line.exists())

    def test_preflight_when_duplicate_legacy_identity_exists_refuses_upgrade(self):
        self._line()
        self.env.cr.execute(
            "ALTER TABLE ngo_budget_line DROP CONSTRAINT ngo_budget_line_allocation_category_unique"
        )
        self._line()
        migration = Path(__file__).parents[1] / "migrations/20.0.1.2.0/pre-migrate.py"
        spec = importlib.util.spec_from_file_location("ngo17_pre", migration)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.assertRaisesRegex(RuntimeError, "duplicate budget line IDs"):
            module.migrate(self.env.cr, "20.0.1.1.0")

    def test_preflight_when_legacy_category_company_mismatches_refuses_upgrade(self):
        line = self._line()
        foreign = self._category("LEGACY_BAD", self.company_b)
        # Migration corruption fixture only; application mutations always use ORM.
        self.env.cr.execute(
            "UPDATE ngo_budget_line SET category_id = %s WHERE id = %s", [foreign.id, line.id]
        )
        migration = Path(__file__).parents[1] / "migrations/20.0.1.2.0/pre-migrate.py"
        spec = importlib.util.spec_from_file_location("ngo17_pre_invalid", migration)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.assertRaisesRegex(RuntimeError, "invalid budget line IDs"):
            module.migrate(self.env.cr, "20.0.1.1.0")

    def test_capacity_when_sibling_hidden_still_rejects_excess_without_audit_mutation(self):
        hidden = self._line(60)
        self._decision(hidden, "action_approve")
        visible = self._line(50, self._category("VISIBLE"))
        self.env["ir.access"].create(
            {
                "name": "Test caller-hidden sibling",
                "model_id": self.env["ir.model"]._get_id("ngo.budget.line"),
                "operation": "r",
                "domain": repr([("id", "!=", hidden.id)]),
            }
        )
        self.env.invalidate_all()
        approver_model = self._model("ngo.budget.line", self.approver)
        self.assertNotIn(hidden.id, approver_model.search([]).ids)
        with self.assertRaises(ValidationError):
            self._decision(visible, "action_approve")
        self.assertEqual(visible.state, "draft")
        self.assertFalse(visible.event_ids)
        self.assertEqual(hidden.sudo().state, "approved")

    def test_audit_when_context_defaults_spoof_company_and_metadata_uses_server_values(self):
        line = self._line()
        self._as_approver(line).with_context(
            default_company_id=self.company_b.id,
            default_create_uid=self.employee.id,
            default_create_date="2000-01-01 00:00:00",
            default_was_legacy=True,
        ).action_approve()
        event = line.event_ids
        self.assertEqual(event.company_id, self.company_a)
        self.assertEqual(event.actor_id, self.approver)
        self.assertEqual(event.create_uid, self.approver)
        self.assertNotEqual(str(event.create_date), "2000-01-01 00:00:00")
        self.assertFalse(event.was_legacy)
