from odoo.exceptions import AccessError, ValidationError

from ..domain.availability import available, open_commitment
from .common import FundingCase

# Literal reconciliation values from NGO-20. The Odoo image need not mount docs.
STAGES = (
    (0, 0, 1000),
    (400, 0, 600),
    (230, 170, 600),
    (230, 170, 600),
    (230, 170, 600),
    (260, 140, 600),
    (200, 140, 660),
    (100, 240, 660),
    (100, 240, 660),
    (100, 240, 660),
    (100, 240, 660),
    (0, 240, 760),
    (0, 200, 800),
    (100, 200, 700),
    (0, 330, 670),
    (0, 350, 650),
)


class TestBudgetAvailability(FundingCase):
    def test_availability_when_ng020_stages_reconcile_matches_contract(self):
        for stage, (open_total, actual, expected) in enumerate(STAGES):
            with self.subTest(stage=stage):
                self.assertEqual(available(1000, actual, open_total), expected)
        self.assertEqual(available(100, 101, 0), -1)
        self.assertEqual(open_commitment(400, 140, 60, False), 200)
        self.assertEqual(open_commitment(400, 140, 60, True), 0)
        self.assertEqual(open_commitment(100, 120, 0, False), 0)

    def test_availability_when_no_budget_or_wrong_company_returns_empty(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        service = self._model("ngo.budget.availability", self.viewer)
        self.assertEqual(
            service.get_availability(grant_ids=[allocation.grant_id.id]),
            {"lines": {}, "totals": {}},
        )
        category = self.env["ngo.budget.category"].create(
            {"code": "AVAIL", "name": "Available", "description": "Availability fixture"}
        )
        line = self.env["ngo.budget.line"].create(
            {"allocation_id": allocation.id, "category_id": category.id, "amount": 100}
        )
        self._as_approver(line).action_approve()
        values = {"budget": 100, "open": 0, "actual": 0, "available": 100}
        before = line.write_date
        self.assertEqual(
            service.get_availability(line_ids=[line.id]),
            {"lines": {line.id: values}, "totals": {line.currency_id.id: values}},
        )
        self.assertEqual(line.write_date, before)
        inaccessible = self._model("ngo.budget.availability", self.manager_b)
        self.assertEqual(
            inaccessible.get_availability(line_ids=[line.id]), {"lines": {}, "totals": {}}
        )
        for user in (self.portal, self.employee):
            with self.assertRaises(AccessError):
                self._model("ngo.budget.availability", user).get_availability(line_ids=[line.id])

    def test_availability_when_filtered_by_category_returns_only_matching_lines(self):
        allocation = self._allocation()
        self._as_approver(allocation).action_approve()
        categories = self.env["ngo.budget.category"].create(
            [
                {
                    "code": "AVAIL_FILTER_A",
                    "name": "Availability Filter A",
                    "description": "Availability category filter test",
                },
                {
                    "code": "AVAIL_FILTER_B",
                    "name": "Availability Filter B",
                    "description": "Availability category filter test",
                },
            ]
        )
        lines = self.env["ngo.budget.line"].create(
            [
                {"allocation_id": allocation.id, "category_id": categories[0].id, "amount": 40},
                {"allocation_id": allocation.id, "category_id": categories[1].id, "amount": 60},
            ]
        )
        self._as_approver(lines).action_approve()
        service = self._model("ngo.budget.availability", self.viewer)

        result = service.get_availability(category_ids=[categories[0].id])

        self.assertSetEqual(set(result["lines"]), {lines[0].id})
        self.assertEqual(
            result["totals"][allocation.currency_id.id],
            {"budget": 40, "open": 0, "actual": 0, "available": 40},
        )
        with self.assertRaises(ValidationError):
            service.get_availability(category_ids=[True])
