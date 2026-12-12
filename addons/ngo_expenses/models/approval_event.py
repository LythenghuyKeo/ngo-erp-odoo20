"""Immutable expense approval history."""

from odoo import api, fields, models
from odoo.exceptions import AccessError


class NgoExpenseApprovalEvent(models.Model):
    _name = "ngo.expense.approval.event"
    _description = "NGO Expense Approval Event"
    _order = "id"
    _rec_name = "request_id"

    request_id = fields.Many2one(
        "ngo.expense.request", required=True, index=True, ondelete="restrict"
    )
    company_id = fields.Many2one(related="request_id.company_id", store=True, index=True)
    stage = fields.Selection(
        [
            ("requester", "Requester"),
            ("expense_manager", "Expense Manager"),
            ("grant_approver", "Grant Approver"),
        ],
        required=True,
        index=True,
    )
    outcome = fields.Selection(
        [
            ("submitted", "Submitted"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("returned", "Returned"),
        ],
        required=True,
    )
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    decided_on = fields.Datetime(required=True)
    reason = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(
            self.env._("Expense approval history is created only by the request workflow.")
        )

    def write(self, vals):
        raise AccessError(self.env._("Expense approval history is immutable."))

    def unlink(self):
        raise AccessError(self.env._("Expense approval history is retained."))

    def _append(self, request, stage, outcome, actor_id, reason):
        values = {
            "request_id": request.id,
            "stage": stage,
            "outcome": outcome,
            "actor_id": actor_id,
            "decided_on": fields.Datetime.now(),
            "reason": reason or False,
        }
        # Capture the original workflow actor, and elevate only to append this
        # server-owned audit row; callers receive no privileged event recordset.
        return super(NgoExpenseApprovalEvent, self.sudo()).create(values)
