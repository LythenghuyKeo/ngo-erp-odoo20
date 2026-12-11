from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user

from .common import ProcurementCase


class TestFundingRelease(ProcurementCase):
    def test_release_when_approver_records_it_retains_and_closes(self):
        budget = self._funding_budget_line(self.env.company, code="RELEASE")
        order, purchase_line = self._purchase_line()
        order.button_confirm()
        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget.id,
            }
        )
        approver = new_test_user(
            self.env, login="ngo_release_approver", groups="ngo_projects.group_funding_approver"
        )
        viewer = new_test_user(
            self.env, login="ngo_release_viewer", groups="ngo_projects.group_ngo_project_viewer"
        )
        with self.assertRaises(AccessError):
            commitment.with_user(viewer).action_release(20, "Not allowed")

        decision = commitment.with_user(approver)
        decision.action_release(20, "Reduced scope")
        self.assertEqual(commitment.open_amount, purchase_line.price_total - 20)
        self.assertEqual(commitment.release_ids.approved_by, approver)
        with self.assertRaises(ValidationError):
            decision.action_release(purchase_line.price_total - 19, "Above remaining")
        decision.action_close("Close remainder")
        self.assertEqual(commitment.open_amount, 0)
        self.assertEqual(commitment.released_amount, 20)
        self.assertEqual(len(commitment.release_ids), 2)
        with self.assertRaises(UserError):
            decision.action_release(1, "Already closed")
