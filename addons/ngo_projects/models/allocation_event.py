"""Retained funding decisions without native chatter/follower disclosure."""

from odoo import api, fields, models
from odoo.exceptions import AccessError


class NgoProjectGrantEvent(models.Model):
    _name = "ngo.project.grant.event"
    _description = "NGO Allocation Decision"
    _order = "id desc"
    _rec_name = "allocation_id"

    allocation_id = fields.Many2one(
        "ngo.project.grant.allocation", required=True, ondelete="restrict"
    )
    grant_id = fields.Many2one(related="allocation_id.grant_id", store=True)
    project_id = fields.Many2one(related="allocation_id.project_id", store=True)
    company_id = fields.Many2one(related="allocation_id.company_id", store=True)
    action = fields.Selection(
        [("approve", "Approve"), ("cancel", "Cancel"), ("return", "Return to Draft")], required=True
    )
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    decided_on = fields.Datetime(required=True)
    reason = fields.Text()
    amount = fields.Monetary(currency_field="currency_id", required=True)
    currency_id = fields.Many2one("res.currency", required=True, ondelete="restrict")
    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(
            self.env._("Funding decisions are created only by the allocation workflow.")
        )

    def write(self, vals):
        raise AccessError(self.env._("Funding decision history is immutable."))

    def unlink(self):
        raise AccessError(self.env._("Funding decision history is retained."))

    def _append(self, allocations, action, actor_id, decided_on, reasons):
        values = [
            {
                "allocation_id": allocation.id,
                "action": action,
                "actor_id": actor_id,
                "decided_on": decided_on,
                "reason": reasons.get(allocation.id, False),
                "amount": allocation.amount,
                "currency_id": allocation.currency_id.id,
                "date_start": allocation.date_start,
                "date_end": allocation.date_end,
            }
            for allocation in allocations
        ]
        # The original actor is captured before sudo. Only trusted workflow snapshots
        # are appended; callers receive no privileged event recordset.
        super(NgoProjectGrantEvent, self.sudo()).create(values)
