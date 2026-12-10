# NGO-15 Pending Security Review

## Direct Odoo ORM approval bypass

Observed: A non-manager purchaser can directly write `state='purchase'` on an ordinary purchase order.

This is not yet an NGO-specific regression because NGO-managed purchase orders have no defined relationship or scope.

Do not introduce a global approval guard without an approved requirement.

## Preserved diagnostic test

```python
class TestPurchaseApprovalSecurity:
    def test_purchaser_direct_state_write_security(self):
        """A purchaser must not bypass the PO approval workflow."""
        from odoo.exceptions import AccessError, UserError
        from odoo.tests.common import new_test_user

        company = self.env.company
        company.write({
            "po_double_validation": "two_step",
            "po_double_validation_amount": 1,
        })
        order, _line = self._purchase_line(company, price=100)

        purchaser = new_test_user(
            self.env,
            login="ngo_procurement_direct_write_purchaser",
            groups="purchase.group_purchase_user",
            company_id=company.id,
            company_ids=[(6, 0, [company.id])],
        )

        order.with_user(purchaser).button_confirm()
        self.assertEqual(order.state, "to approve")

        try:
            with self.env.cr.savepoint():
                order.with_user(purchaser).write({
                    "state": "purchase",
                })
        except (AccessError, UserError):
            pass

        self.assertEqual(
            order.state,
            "to approve",
            "SECURITY: A purchaser bypassed approval using direct ORM write.",
        )

```

## Required follow-up

- Define the NGO expense-request approval workflow.
- Define the NGO request-to-PO relationship.
- Add a scoped authorization guard.
- Restore this regression test against an NGO-managed PO.
