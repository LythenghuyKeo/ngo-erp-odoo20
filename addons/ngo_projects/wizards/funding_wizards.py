"""Transient prompts that collect a required reason for funding corrections.

The wizards only capture the reason and delegate to the server-side action, which
owns every authorization and validation check.
"""

from odoo import fields, models
from odoo.exceptions import UserError


class NgoFundingReceiptReverseWizard(models.TransientModel):
    _name = "ngo.funding.receipt.reverse.wizard"
    _description = "Reverse Donor Funding Receipt"

    receipt_id = fields.Many2one(
        "ngo.funding.receipt",
        required=True,
        readonly=True,
        default=lambda self: self.env.context.get("active_id"),
    )
    reason = fields.Char(required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.receipt_id:
            raise UserError(self.env._("Select a receipt to reverse."))
        return self.receipt_id.action_reverse(reason=self.reason)


class NgoFundingScheduleCancelWizard(models.TransientModel):
    _name = "ngo.funding.schedule.cancel.wizard"
    _description = "Cancel Donor Funding Installment"

    schedule_id = fields.Many2one(
        "ngo.funding.schedule",
        required=True,
        readonly=True,
        default=lambda self: self.env.context.get("active_id"),
    )
    reason = fields.Char(required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.schedule_id:
            raise UserError(self.env._("Select an installment to cancel."))
        return self.schedule_id.action_cancel(reason=self.reason)
