from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.adjustment_rules import (
    reduction_floor,
    validate_adjustment_deltas,
    validate_effective_date,
    validate_reason,
)
from .common import FundingCase


class TestAdjustmentRules(FundingCase):
    def test_deltas_when_shape_matches_kind_accepts(self):
        validate_adjustment_deltas("increase", [50.0])
        validate_adjustment_deltas("decrease", [-50.0])
        validate_adjustment_deltas("transfer", [-40.0, 40.0])
        validate_adjustment_deltas("transfer", [-0.3, 0.1, 0.2])

    def test_deltas_when_shape_contradicts_kind_rejects(self):
        invalid = (
            ("increase", [-1.0]),
            ("increase", [1.0, 1.0]),
            ("decrease", [1.0]),
            ("transfer", [10.0]),
            ("transfer", [10.0, -5.0]),
            ("transfer", [5.0, 5.0]),
            ("increase", [0.0]),
            ("increase", [float("nan")]),
            ("increase", []),
            ("other", [1.0]),
        )
        for kind, deltas in invalid:
            with self.subTest(kind=kind, deltas=deltas), self.assertRaises(ValueError):
                validate_adjustment_deltas(kind, deltas)

    def test_reason_and_date_when_blank_or_outside_window_rejects(self):
        self.assertEqual(validate_reason("  Needed  "), "Needed")
        with self.assertRaises(ValueError):
            validate_reason("   ")
        with self.assertRaises(ValueError):
            validate_effective_date(None, "2026-02-01", "2026-11-30")
        with self.assertRaises(ValueError):
            validate_effective_date("2026-12-01", "2026-02-01", "2026-11-30")
        validate_effective_date("2026-11-30", "2026-02-01", "2026-11-30")

    def test_floor_when_line_has_exposure_returns_amount_minus_available(self):
        self.assertEqual(reduction_floor(300, 100), 200)
        self.assertEqual(reduction_floor(300, -20), 320)


class TestBudgetAdjustment(FundingCase):
    def setUp(self):
        super().setUp()
        self.allocation = self._allocation(amount=1000)
        self._as_approver(self.allocation).action_approve()
        self.equipment = self._line("ADJ_EQUIP", 300)
        self.training = self._line("ADJ_TRAIN", 400)

    def _line(self, code, amount):
        category = self.env["ngo.budget.category"].create(
            {
                "code": code,
                "name": code,
                "description": "Adjustment test",
                "company_id": self.allocation.company_id.id,
            }
        )
        line = self.env["ngo.budget.line"].create(
            {"allocation_id": self.allocation.id, "category_id": category.id, "amount": amount}
        )
        self._as_approver(line).action_approve()
        return line

    def _request(self, kind, rows, user=None, allocation=None, **overrides):
        user = user or self.manager
        allocation = allocation or self.allocation
        return self._model("ngo.budget.adjustment", user, allocation.company_id).create(
            {
                "allocation_id": allocation.id,
                "kind": kind,
                "reason": "Donor approved a scope change",
                "effective_date": "2026-06-01",
                "line_ids": [
                    (0, 0, {"budget_line_id": line.id, "delta": delta}) for line, delta in rows
                ],
                **overrides,
            }
        )

    def _decide(self, adjustment, action="action_approve", user=None):
        user = user or self.approver
        return getattr(
            adjustment.with_user(user).with_context(allowed_company_ids=[self.company_a.id]),
            action,
        )()

    def _spend(self, line, open_amount):
        self.patch(
            self.env.registry["ngo.budget.availability"],
            "_open_by_line",
            lambda model, lines: {line.id: open_amount},
        )

    def test_increase_when_approved_keeps_original_and_records_history(self):
        adjustment = self._request("increase", [(self.equipment, 200)])
        self._decide(adjustment)

        self.assertEqual(self.equipment.amount, 500)
        self.assertEqual(self.equipment.original_amount, 300)
        self.assertEqual(adjustment.state, "approved")
        self.assertEqual(adjustment.decided_by, self.approver)
        self.assertTrue(adjustment.decided_on)
        row = adjustment.line_ids
        self.assertEqual((row.amount_before, row.delta, row.amount_after), (300, 200, 500))
        self.assertEqual(self.equipment.adjustment_row_ids, row)

    def test_adjustments_when_chained_keep_ordered_snapshots(self):
        first = self._request("increase", [(self.equipment, 200)])
        self._decide(first)
        second = self._request("decrease", [(self.equipment, -250)])
        self._decide(second)

        self.assertEqual(self.equipment.amount, 250)
        self.assertEqual(self.equipment.original_amount, 300)
        rows = self.equipment.adjustment_row_ids.sorted("id")
        self.assertEqual(rows.mapped("amount_before"), [300, 500])
        self.assertEqual(rows.mapped("amount_after"), [500, 250])

    def test_increase_when_exceeding_unassigned_allocation_rejects(self):
        adjustment = self._request("increase", [(self.equipment, 400)])

        with self.assertRaises(ValidationError):
            self._decide(adjustment)
        self.assertEqual(self.equipment.amount, 300)
        self.assertEqual(adjustment.state, "draft")

    def test_increase_when_exactly_filling_allocation_succeeds(self):
        self._decide(self._request("increase", [(self.equipment, 300)]))

        self.assertEqual(self.equipment.amount, 600)

    def test_decrease_when_below_open_exposure_rejects(self):
        self._spend(self.equipment, 250)
        adjustment = self._request("decrease", [(self.equipment, -100)])

        with self.assertRaises(ValidationError):
            self._decide(adjustment)
        self.assertEqual(self.equipment.amount, 300)
        self.assertEqual(adjustment.state, "draft")

    def test_decrease_when_exactly_at_open_exposure_succeeds(self):
        self._spend(self.equipment, 250)
        self._decide(self._request("decrease", [(self.equipment, -50)]))

        self.assertEqual(self.equipment.amount, 250)

    def test_transfer_when_balanced_moves_money_atomically(self):
        adjustment = self._request("transfer", [(self.training, -150), (self.equipment, 150)])
        self._decide(adjustment)

        self.assertEqual((self.training.amount, self.equipment.amount), (250, 450))
        self.assertEqual(adjustment.line_ids.mapped("amount_after"), [250, 450])

    def test_transfer_when_source_has_open_exposure_rejects_both_rows(self):
        self._spend(self.training, 350)
        adjustment = self._request("transfer", [(self.training, -100), (self.equipment, 100)])

        with self.assertRaises(ValidationError):
            self._decide(adjustment)
        self.assertEqual((self.training.amount, self.equipment.amount), (400, 300))

    def test_request_when_transfer_does_not_net_to_zero_rejects(self):
        with self.assertRaises(ValidationError):
            self._request("transfer", [(self.training, -100), (self.equipment, 90)])

    def test_request_when_invalid_target_or_text_rejects(self):
        other = self._allocation(
            grant=self.allocation.grant_id,
            project=self._project(code="NGO29-OTHER", manager=self.manager),
            amount=100,
        )
        draft_line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.env["ngo.budget.category"]
                .create({"code": "ADJ_DRAFT", "name": "d", "description": "d"})
                .id,
                "amount": 10,
            }
        )
        cases = (
            {"rows": [(draft_line, 5)]},
            {"rows": [(self.equipment, 5), (self.equipment, 5)], "kind": "transfer"},
            {"rows": [(self.equipment, 5)], "reason": "  "},
            {"rows": [(self.equipment, 5)], "effective_date": "2027-01-01"},
            {"rows": [(self.equipment, 5)], "allocation": other},
        )
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValidationError):
                self._request(
                    case.get("kind", "increase"),
                    case["rows"],
                    allocation=case.get("allocation"),
                    **{k: v for k, v in case.items() if k in {"reason", "effective_date"}},
                )

    def test_request_when_allocation_is_unapproved_rejects(self):
        draft_allocation = self._allocation(
            grant=self.allocation.grant_id,
            project=self._project(code="NGO29-DRAFT", manager=self.manager),
            amount=100,
        )
        with self.assertRaises(ValidationError):
            self._request("increase", [(self.equipment, 5)], allocation=draft_allocation)

    def test_approve_when_requester_is_approver_rejects_self_decision(self):
        project = self._project(code="NGO29-SELF", manager=self.preparer_approver)
        allocation = self._allocation(
            grant=self._grant(), project=project, amount=100, user=self.preparer_approver
        )
        self._as_approver(allocation).action_approve()
        line = self._line_for(allocation, "ADJ_SELF", 50)
        adjustment = self._request(
            "increase", [(line, 10)], user=self.preparer_approver, allocation=allocation
        )

        with self.assertRaises(UserError):
            self._decide(adjustment, user=self.preparer_approver)
        self.assertEqual(adjustment.state, "draft")

    def _line_for(self, allocation, code, amount):
        category = self.env["ngo.budget.category"].create(
            {"code": code, "name": code, "description": "Adjustment test"}
        )
        line = self.env["ngo.budget.line"].create(
            {"allocation_id": allocation.id, "category_id": category.id, "amount": amount}
        )
        self._as_approver(line).action_approve()
        return line

    def test_approve_when_called_by_non_approver_denies_access(self):
        adjustment = self._request("increase", [(self.equipment, 10)])

        for user in (self.manager, self.viewer, self.employee):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self._decide(adjustment, user=user)
        self.assertEqual(adjustment.state, "draft")

    def test_request_when_user_is_unassigned_or_read_only_denies_access(self):
        for user in (self.other_manager, self.viewer, self.employee, self.portal):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self._request("increase", [(self.equipment, 10)], user=user)

    def test_request_when_other_company_user_acts_denies_access(self):
        with self.assertRaises(AccessError):
            self._request("increase", [(self.equipment, 10)], user=self.manager_b)

    def test_decided_adjustment_when_edited_or_deleted_is_retained(self):
        adjustment = self._request("increase", [(self.equipment, 10)])
        self._decide(adjustment)
        as_approver = adjustment.with_user(self.approver)

        with self.assertRaises(UserError):
            as_approver.write({"reason": "Rewritten history"})
        with self.assertRaises(UserError):
            as_approver.line_ids.write({"delta": 99})
        with self.assertRaises(UserError):
            as_approver.unlink()
        with self.assertRaises(AccessError):
            as_approver.write({"state": "draft"})
        with self.assertRaises(UserError):
            self._decide(adjustment)

    def test_line_when_amount_written_directly_after_approval_still_rejects(self):
        with self.assertRaises(UserError):
            self._as_approver(self.equipment).write({"amount": 999})
        with self.assertRaises(AccessError):
            self._as_approver(self.equipment).write({"original_amount": 1})
        with self.assertRaises(AccessError):
            self._as_approver(self.equipment).write({"adjustment_row_ids": []})

    def test_snapshot_when_forged_on_create_or_write_denies_access(self):
        with self.assertRaises(AccessError):
            self._request("increase", [(self.equipment, 10)], state="approved")
        adjustment = self._request("increase", [(self.equipment, 10)])
        with self.assertRaises(AccessError):
            adjustment.line_ids.write({"amount_after": 1})

    def test_reject_when_reason_given_keeps_amounts_and_records_decision(self):
        adjustment = self._request("decrease", [(self.equipment, -10)])
        with self.assertRaises(ValidationError):
            self._decide(adjustment, "action_reject")
        adjustment.with_user(self.approver).write({"decision_reason": "Not justified"})
        self._decide(adjustment, "action_reject")

        self.assertEqual(adjustment.state, "rejected")
        self.assertEqual(adjustment.decided_by, self.approver)
        self.assertEqual(self.equipment.amount, 300)
        with self.assertRaises(UserError):
            self._decide(adjustment)

    def test_decision_reason_when_requester_writes_denies_access(self):
        adjustment = self._request("increase", [(self.equipment, 10)])

        with self.assertRaises(AccessError):
            adjustment.with_user(self.manager).write({"decision_reason": "Self-approved"})

    def test_original_amount_when_line_first_approved_is_recorded(self):
        draft = self.env["ngo.budget.line"].create(
            {
                "allocation_id": self.allocation.id,
                "category_id": self.env["ngo.budget.category"]
                .create({"code": "ADJ_NEW", "name": "n", "description": "n"})
                .id,
                "amount": 120,
            }
        )
        self.assertFalse(draft.original_amount)
        self._as_approver(draft).action_approve()
        self.assertEqual(draft.original_amount, 120)

    def test_history_when_viewer_reads_decided_adjustment_is_visible_but_read_only(self):
        adjustment = self._request("increase", [(self.equipment, 10)])
        self._decide(adjustment)
        as_viewer = adjustment.with_user(self.viewer).with_context(
            allowed_company_ids=[self.company_a.id]
        )

        self.assertEqual(as_viewer.line_ids.amount_after, 310)
        with self.assertRaises(AccessError):
            as_viewer.write({"reason": "Edited by viewer"})

    def test_request_when_effective_date_on_window_edges_is_accepted(self):
        for day in ("2026-02-01", "2026-11-30"):
            with self.subTest(day=day):
                self._request("increase", [(self.equipment, 5)], effective_date=day)
        with self.assertRaises(ValidationError):
            self._request("increase", [(self.equipment, 5)], effective_date="2026-01-31")

    def test_pending_request_when_approver_edits_content_denies_access(self):
        adjustment = self._request("increase", [(self.equipment, 10)])
        as_approver = adjustment.with_user(self.approver).with_context(
            allowed_company_ids=[self.company_a.id]
        )

        with self.assertRaises(AccessError):
            as_approver.write({"reason": "Changed by approver"})
        with self.assertRaises(AccessError):
            as_approver.line_ids.write({"delta": 700})
        with self.assertRaises(AccessError):
            as_approver.write(
                {"line_ids": [(0, 0, {"budget_line_id": self.training.id, "delta": 5})]}
            )
        self.assertEqual(adjustment.line_ids.delta, 10)
