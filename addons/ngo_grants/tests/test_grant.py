from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase

from ..domain.grant_rules import next_grant_state, validate_grant


class TestGrant(TransactionCase):
    """Runs in an Odoo test database using real ORM transactions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.donor = cls.env["res.partner"].create({"name": "Test Donor"})

    def _create_grant(self, **overrides):
        values = {"name": "Test Grant", "donor_id": self.donor.id, "amount": 100.0}
        values.update(overrides)
        return self.env["ngo.grant"].create(values)

    def test_grant_creation(self):
        grant = self._create_grant()
        self.assertEqual(grant.state, "draft")
        self.assertEqual(grant.amount, 100.0)

    def test_amount_cannot_be_negative(self):
        with self.assertRaises(ValidationError):
            self._create_grant(amount=-1)

    def test_activating_grant(self):
        grant = self._create_grant()
        grant.action_activate()
        self.assertEqual(grant.state, "active")
        grant.action_close()
        self.assertEqual(grant.state, "closed")
        with self.assertRaises(UserError):
            grant.action_activate()

    def test_pure_rules(self):
        with self.assertRaises(ValueError):
            validate_grant(0, None, None)
        self.assertEqual(next_grant_state("draft", "activate"), "active")
