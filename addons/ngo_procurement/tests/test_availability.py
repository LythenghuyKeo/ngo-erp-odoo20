from odoo.addons.ngo_projects.tests.common import FundingCase


class TestProcurementAvailability(FundingCase):
    def test_availability_when_many_lines_keeps_query_count_constant(self):
        allocation = self._allocation(amount=100)
        self._as_approver(allocation).action_approve()
        categories = self.env["ngo.budget.category"].create(
            [
                {"code": f"LINE_{index}", "name": f"Line {index}", "description": "Query fixture"}
                for index in range(20)
            ]
        )
        lines = self.env["ngo.budget.line"].create(
            [
                {"allocation_id": allocation.id, "category_id": category.id, "amount": 5}
                for category in categories
            ]
        )
        self._as_approver(lines).action_approve()
        service = self._model("ngo.budget.availability", self.viewer)
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        one = service.get_availability(line_ids=lines[:1].ids)
        expected = self.env.cr.sql_log_count - before

        self.env.invalidate_all()
        with self.assertQueryCount(expected, flush=False):
            many = service.get_availability(line_ids=lines.ids)
        self.assertEqual(len(one["lines"]), 1)
        self.assertEqual(len(many["lines"]), 20)
        self.assertEqual(many["totals"][allocation.currency_id.id]["budget"], 100)
