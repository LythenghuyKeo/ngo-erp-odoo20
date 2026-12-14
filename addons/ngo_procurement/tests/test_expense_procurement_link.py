from odoo.addons.ngo_expenses.tests.common import FundingCase
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user


class TestExpenseProcurementLink(FundingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.auto_project_sequence = 0
        cls.purchase_user = new_test_user(
            cls.env,
            login="ngo23_purchase_user",
            groups="purchase.group_purchase_user",
            company_id=cls.company_a.id,
            company_ids=[(6, 0, [cls.company_a.id, cls.company_b.id])],
        )
        cls.purchase_user_a = new_test_user(
            cls.env,
            login="ngo23_purchase_user_a",
            groups="purchase.group_purchase_user",
            company_id=cls.company_a.id,
            company_ids=[(6, 0, [cls.company_a.id])],
        )
        cls.purchase_manager = new_test_user(
            cls.env,
            login="ngo23_purchase_manager",
            groups="purchase.group_purchase_manager",
            company_id=cls.company_a.id,
            company_ids=[(6, 0, [cls.company_a.id])],
        )
        cls.expense_manager_b = new_test_user(
            cls.env,
            login="ngo23_expense_manager_b",
            groups="ngo_expenses.group_expense_manager",
            company_id=cls.company_b.id,
            company_ids=[(6, 0, [cls.company_b.id])],
        )
        cls.funding_approver_b = new_test_user(
            cls.env,
            login="ngo23_funding_approver_b",
            groups="ngo_projects.group_funding_approver",
            company_id=cls.company_b.id,
            company_ids=[(6, 0, [cls.company_b.id])],
        )

    def _approved_expense(self, company=None, project=None, grant=None, vendor=None):
        company = company or self.company_a
        grant = grant or self._grant(company=company)
        if not project:
            self.__class__.auto_project_sequence += 1
            project = self._project(
                code=f"NGO23-AUTO-{self.__class__.auto_project_sequence}",
                company=company,
            )

        requester = self.requester if company == self.company_a else self.requester_b
        category = self.category_a if company == self.company_a else self.category_b
        approver = self.approver if company == self.company_a else self.funding_approver_b
        self._approved_budget_line(
            grant,
            project,
            amount=100,
            category=category,
            approver=approver,
        )
        request = self._expense(
            grant=grant,
            project=project,
            category=category,
            user=requester,
            vendor_id=(vendor or self.vendor).id,
        )
        request.with_user(requester).action_submit()
        manager = self.expense_manager if company == self.company_a else self.expense_manager_b
        approver = (
            self.expense_grant_approver if company == self.company_a else self.grant_approver_b
        )
        request.with_user(manager).action_approve()
        request.with_user(approver).action_approve()
        return request

    def _purchase_order(self, company=None, vendor=None, user=None):
        company = company or self.company_a
        user = user or self.purchase_user
        return (
            self.env["purchase.order"]
            .with_user(user)
            .with_context(allowed_company_ids=user.company_ids.ids)
            .create(
                {
                    "partner_id": (vendor or self.vendor).id,
                    "company_id": company.id,
                }
            )
        )

    def _purchase_line(self, order, price_unit=100):
        product = self.env["product.product"].create(
            {
                "name": "NGO-23 Procurement Test Product",
                "purchase_ok": True,
            }
        )
        return self.env["purchase.order.line"].create(
            {
                "order_id": order.id,
                "product_id": product.id,
                "name": "NGO-23 Procurement Test Line",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": price_unit,
                "tax_ids": [(6, 0, [])],
                "date_planned": "2026-11-25 09:00:00",
            }
        )

    def test_purchase_order_when_linked_to_approved_expense_succeeds(self):
        request = self._approved_expense()
        order = self._purchase_order()

        order.write({"ngo_expense_request_id": request.id})

        self.assertEqual(order.ngo_expense_request_id, request)
        self.assertEqual(order.ngo_active_expense_request_id, request)
        linked_orders = request.with_user(self.purchase_user).purchase_order_ids
        self.assertEqual(linked_orders, order)

    def test_purchase_order_when_created_with_expense_link_rejects(self):
        request = self._approved_expense()
        purchase_order_model = (
            self.env["purchase.order"]
            .with_user(self.purchase_user)
            .with_context(allowed_company_ids=self.purchase_user.company_ids.ids)
        )

        with self.assertRaises(UserError):
            purchase_order_model.create(
                {
                    "partner_id": self.vendor.id,
                    "company_id": self.company_a.id,
                    "ngo_expense_request_id": request.id,
                }
            )

        with self.assertRaises(UserError):
            purchase_order_model.with_context(
                default_ngo_expense_request_id=request.id,
                default_state="purchase",
            ).create({"partner_id": self.vendor.id, "company_id": self.company_a.id})

        with self.assertRaises(AccessError):
            purchase_order_model.with_context(
                default_ngo_active_expense_request_id=request.id
            ).create({"partner_id": self.vendor.id, "company_id": self.company_a.id})

        self.assertFalse(
            self.env["purchase.order"].sudo().search([("ngo_expense_request_id", "=", request.id)])
        )

    def test_purchase_order_when_request_is_not_fully_approved_rejects(self):
        request = self._expense()
        request.with_user(self.requester).action_submit()
        order = self._purchase_order()

        with self.assertRaises((AccessError, ValidationError)):
            order.write({"ngo_expense_request_id": request.id})

        self.assertFalse(order.ngo_expense_request_id)

    def test_purchase_order_when_vendor_or_company_mismatches_rejects(self):
        request = self._approved_expense()
        different_vendor = self.env["res.partner"].create({"name": "Different NGO-23 Vendor"})
        wrong_vendor_order = self._purchase_order(vendor=different_vendor)

        with self.assertRaises(ValidationError):
            wrong_vendor_order.write({"ngo_expense_request_id": request.id})

        wrong_company_order = self._purchase_order(company=self.company_b)
        with self.assertRaises((UserError, ValidationError)):
            wrong_company_order.write({"ngo_expense_request_id": request.id})

        self.assertFalse(wrong_vendor_order.ngo_expense_request_id)
        self.assertFalse(wrong_company_order.ngo_expense_request_id)

    def test_purchase_order_when_existing_commitment_funding_mismatches_rejects(self):
        request_grant = self._grant(agreement_reference="NGO23-TARGET")
        request_project = self._project(code="NGO23-TARGET")
        request = self._approved_expense(grant=request_grant, project=request_project)

        other_grant = self._grant(agreement_reference="NGO23-OTHER")
        other_project = self._project(code="NGO23-OTHER")
        other_allocation = self._allocation(grant=other_grant, project=other_project)
        self._as_approver(other_allocation).action_approve()
        budget_line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": other_allocation.id,
                "category_id": self.category_a.id,
                "amount": 100,
            }
        )

        order = self._purchase_order()
        purchase_line = self._purchase_line(order)
        self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )

        with self.assertRaises(ValidationError):
            order.write({"ngo_expense_request_id": request.id})

        self.assertFalse(order.ngo_expense_request_id)

    def test_purchase_order_when_commitment_references_another_expense_rejects(self):
        request = self._approved_expense()
        other_request = self._approved_expense(grant=request.grant_id)
        project = self._project(code="NGO23-COMMITMENT")
        allocation = self._allocation(grant=request.grant_id, project=project)
        self._as_approver(allocation).action_approve()
        budget_line = self.env["ngo.budget.line"].create(
            {
                "allocation_id": allocation.id,
                "category_id": self.category_a.id,
                "amount": 100,
            }
        )
        order = self._purchase_order()
        purchase_line = self._purchase_line(order)
        self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
                "expense_request_id": other_request.id,
            }
        )

        with self.assertRaises(ValidationError):
            order.write({"ngo_expense_request_id": request.id})

        self.assertFalse(order.ngo_expense_request_id)

    def test_purchase_order_when_linked_request_already_has_active_order_rejects(self):
        request = self._approved_expense()
        first = self._purchase_order()
        second = self._purchase_order()
        first.write({"ngo_expense_request_id": request.id})

        with self.assertRaises(ValidationError):
            second.write({"ngo_expense_request_id": request.id})

        self.assertEqual(first.ngo_active_expense_request_id, request)
        self.assertFalse(second.ngo_expense_request_id)

    def test_purchase_order_when_request_reservation_was_released_rejects(self):
        request = self._approved_expense()
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", request.id)]
        )
        reservation.with_user(self.approver).action_release("Request withdrawn")
        order = self._purchase_order()

        with self.assertRaisesRegex(ValidationError, "active reservation"):
            order.write({"ngo_expense_request_id": request.id})

        self.assertEqual(request.state, "reservation_released")
        self.assertFalse(order.ngo_expense_request_id)

    def test_funding_approver_when_active_rfq_exists_release_is_denied(self):
        request = self._approved_expense()
        order = self._purchase_order()
        order.write({"ngo_expense_request_id": request.id})
        reservation = self.env["ngo.funding.reservation"].search(
            [("expense_request_id", "=", request.id)]
        )

        with self.assertRaisesRegex(UserError, "Cancel the active RFQ"):
            reservation.with_user(self.approver).action_release("Request withdrawn")

        self.assertEqual(reservation.state, "reserved")
        self.assertEqual(request.state, "approved_pending_reservation")
        self.assertEqual(order.ngo_expense_request_id, request)

    def test_purchase_order_when_cancelled_link_is_replaced_retains_history(self):
        request = self._approved_expense()
        cancelled_order = self._purchase_order()
        cancelled_order.write({"ngo_expense_request_id": request.id})
        cancelled_order.button_cancel()

        replacement = self._purchase_order()
        replacement.write({"ngo_expense_request_id": request.id})

        self.assertEqual(cancelled_order.ngo_expense_request_id, request)
        self.assertFalse(cancelled_order.ngo_active_expense_request_id)
        self.assertEqual(replacement.ngo_active_expense_request_id, request)
        linked_orders = request.with_user(self.purchase_user).purchase_order_ids
        self.assertSetEqual(set(linked_orders.ids), {cancelled_order.id, replacement.id})

    def _linked_order(self, request, price_unit=50, user=None):
        order = self._purchase_order(user=user)
        order.write({"ngo_expense_request_id": request.id})
        self._purchase_line(order, price_unit=price_unit)
        return order

    def _as(self, order, user):
        return order.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _reservation(self, request):
        return self.env["ngo.funding.reservation"].search([("expense_request_id", "=", request.id)])

    def test_purchase_order_when_total_equals_reservation_confirms(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=50)

        self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(order.state, "purchase")
        self.assertEqual(self._reservation(request).state, "reserved")
        self.assertEqual(order.ngo_active_expense_request_id, request)

    def test_purchase_order_when_total_below_reservation_confirms_and_keeps_reservation(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=30)

        self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(order.state, "purchase")
        self.assertEqual(self._reservation(request).amount, 50)

    def test_purchase_order_when_total_exceeds_reservation_rejects_confirmation(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=60)

        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(order.state, "draft")
        self.assertEqual(self._reservation(request).state, "reserved")

    def test_purchase_order_when_confirmed_by_direct_write_applies_same_check(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=60)

        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            self._as(order, self.purchase_manager).write({"state": "purchase"})
        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            self._as(order, self.purchase_manager).write({"state": "done"})

        self.assertEqual(order.state, "draft")

    def test_purchase_order_when_currency_differs_rejects_confirmation(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=10)
        other = self.env.ref("base.EUR")
        if other == order.currency_id:
            other = self.env.ref("base.USD")
        other.active = True
        order.write({"currency_id": other.id})

        with self.assertRaisesRegex(ValidationError, "currency must match"):
            self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(order.state, "draft")

    def test_purchase_order_when_reservation_inactive_rejects_confirmation(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=10)
        reservation = self._reservation(request)
        # Simulate a reservation lost after linking; only the workflow can do this for real.
        self.env.cr.execute(
            "UPDATE ngo_funding_reservation SET state = 'released' WHERE id = %s",
            [reservation.id],
        )
        reservation.invalidate_recordset()

        with self.assertRaisesRegex(ValidationError, "active expense reservation"):
            self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(order.state, "draft")

    def test_funding_approver_when_confirmed_order_exists_release_is_denied(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=50)
        self._as(order, self.purchase_user).button_confirm()

        with self.assertRaisesRegex(UserError, "Cancel the active RFQ"):
            self._reservation(request).with_user(self.approver).action_release("Withdrawn")

        self.assertEqual(self._reservation(request).state, "reserved")
        self.assertEqual(request.state, "approved_pending_reservation")

    def test_purchase_order_when_confirmed_line_is_raised_over_reservation_rejects(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=50)
        self._as(order, self.purchase_user).button_confirm()

        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            order.order_line.write({"price_unit": 60})
        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            self._purchase_line(order, price_unit=1)

        self.assertEqual(order.amount_total, 50)

    def test_purchase_order_when_confirmed_then_cancelled_allows_replacement_rfq(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=50)
        self._as(order, self.purchase_user).button_confirm()
        self._as(order, self.purchase_manager).button_cancel()

        replacement = self._purchase_order()
        replacement.write({"ngo_expense_request_id": request.id})

        self.assertEqual(order.state, "cancel")
        self.assertEqual(self._reservation(request).state, "reserved")
        self.assertEqual(replacement.ngo_active_expense_request_id, request)

    def test_purchase_order_when_non_purchaser_confirms_linked_order_is_denied(self):
        request = self._approved_expense()
        order = self._linked_order(request, price_unit=50)

        with self.assertRaises(AccessError):
            self._as(order, self.requester).button_confirm()

        self.assertEqual(order.state, "draft")

    def test_purchase_order_when_linked_cannot_be_reassigned_or_deleted(self):
        request = self._approved_expense()
        order = self._purchase_order()
        order.write({"ngo_expense_request_id": request.id})

        with self.assertRaises(UserError):
            order.write({"state": "bogus"})
        with self.assertRaises(UserError):
            order.write({"ngo_expense_request_id": False})
        with self.assertRaises(UserError):
            order.unlink()

        self.assertEqual(order.state, "draft")
        self.assertEqual(order.ngo_expense_request_id, request)

    def test_purchase_order_when_two_step_approval_exceeds_reservation_rejects_approval(self):
        request = self._approved_expense()
        self.company_a.write(
            {
                "po_double_validation": "two_step",
                "po_double_validation_amount": 1,
            }
        )
        order = self._linked_order(request, price_unit=60)
        order.button_confirm()

        self.assertEqual(order.state, "to approve")
        with self.assertRaisesRegex(ValidationError, "exceeds the reserved amount"):
            self._as(order, self.purchase_manager).button_approve()

        self.assertEqual(order.state, "to approve")

    def test_purchase_order_when_copied_does_not_duplicate_expense_source(self):
        request = self._approved_expense()
        order = self._purchase_order()
        order.write({"ngo_expense_request_id": request.id})

        duplicate = self._as(order, self.purchase_user).copy()

        self.assertFalse(duplicate.ngo_expense_request_id)

    def test_purchase_user_when_reading_requests_sees_only_eligible_company_records(self):
        eligible = self._approved_expense()
        draft = self._expense()
        foreign = self._approved_expense(company=self.company_b)
        request_model = (
            self.env["ngo.expense.request"]
            .with_user(self.purchase_user_a)
            .with_context(allowed_company_ids=[self.company_a.id])
        )

        self.assertTrue(request_model.search([("id", "=", eligible.id)]))
        self.assertFalse(request_model.search([("id", "=", draft.id)]))
        self.assertFalse(request_model.search([("id", "=", foreign.id)]))

    def test_non_purchaser_when_reading_or_linking_expenses_is_denied(self):
        request = self._approved_expense()
        employee = new_test_user(
            self.env,
            login="ngo23_non_purchaser",
            groups="base.group_user",
            company_id=self.company_a.id,
            company_ids=[(6, 0, [self.company_a.id])],
        )
        order = self._purchase_order()

        with self.assertRaises(AccessError):
            self.env["ngo.expense.request"].with_user(employee).search([])
        with self.assertRaises(AccessError):
            order.with_user(employee).write({"ngo_expense_request_id": request.id})
