"""Immutable budget decision evidence, separate from follower notifications."""

from odoo import api, fields, models
from odoo.exceptions import AccessError


class NgoBudgetEvent(models.Model):
    _name = "ngo.budget.event"
    _description = "NGO Budget Decision"
    _order = "id desc"
    _rec_name = "budget_id"

    budget_id = fields.Many2one("ngo.budget.line", required=True, ondelete="restrict")
    category_id = fields.Many2one("ngo.budget.category", required=True, ondelete="restrict")
    company_id = fields.Many2one(related="budget_id.company_id", store=True)
    old_state = fields.Char(required=True)
    new_state = fields.Char(required=True)
    action = fields.Char(required=True)
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    decided_on = fields.Datetime(required=True)
    reason = fields.Text()
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one("res.currency", required=True, ondelete="restrict")
    was_legacy = fields.Boolean()

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(self.env._("Budget decisions are created only by the workflow."))

    def write(self, vals):
        raise AccessError(self.env._("Budget decision history is immutable."))

    def unlink(self):
        raise AccessError(self.env._("Budget decision history is retained."))

    def _append(self, values):
        # Only trusted workflow snapshots, original actor already captured. No
        # privileged recordset or financial notification is returned to callers.
        clean = {
            key: value for key, value in self.env.context.items() if not key.startswith("default_")
        }
        super(NgoBudgetEvent, self.with_context(clean).sudo()).create(values)
