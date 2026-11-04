"""Odoo ORM adapter for the NGO grant domain."""

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..domain.grant_rules import next_grant_state, validate_grant


class NgoGrant(models.Model):
    _name = "ngo.grant"
    _description = "NGO Grant"
    _order = "id desc"

    name = fields.Char(required=True)
    donor_id = fields.Many2one("res.partner", string="Donor", required=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    start_date = fields.Date()
    end_date = fields.Date()
    state = fields.Selection(
        [("draft", "Draft"), ("active", "Active"), ("closed", "Closed")],
        default="draft",
        required=True,
    )

    @api.constrains("amount", "start_date", "end_date")
    def _check_grant_rules(self):
        for grant in self:
            try:
                validate_grant(grant.amount, grant.start_date, grant.end_date)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    def action_activate(self):
        self._check_manager_access()
        for grant in self:
            try:
                grant.state = next_grant_state(grant.state, "activate")
            except ValueError as exc:
                raise UserError(str(exc)) from exc

    def action_close(self):
        self._check_manager_access()
        for grant in self:
            try:
                grant.state = next_grant_state(grant.state, "close")
            except ValueError as exc:
                raise UserError(str(exc)) from exc

    def _check_manager_access(self):
        if not self.env.user.has_group("ngo_grants.group_grant_manager"):
            raise UserError("Only Grant Managers can change a grant's status.")
