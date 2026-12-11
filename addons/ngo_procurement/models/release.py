from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class NgoFundingRelease(models.Model):
    _name = "ngo.funding.release"
    _description = "NGO Funding Release"
    _order = "id"

    commitment_id = fields.Many2one(
        "ngo.funding.commitment", required=True, index=True, ondelete="restrict"
    )
    company_id = fields.Many2one(related="commitment_id.company_id", store=True)
    currency_id = fields.Many2one(related="commitment_id.currency_id", store=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    is_final = fields.Boolean(readonly=True)
    reason = fields.Text(required=True)
    approved_by = fields.Many2one("res.users", required=True, readonly=True, ondelete="restrict")
    approved_on = fields.Datetime(required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(self.env._("Use the commitment release actions."))
        return super().create(vals_list)

    @api.constrains("amount", "is_final", "reason")
    def _check_release(self):
        for release in self:
            comparison = release.currency_id.compare_amounts(release.amount, 0)
            if (release.is_final and comparison != 0) or (not release.is_final and comparison <= 0):
                raise ValidationError(
                    self.env._("Use a positive partial release or a zero-value closure.")
                )
            if not (release.reason or "").strip():
                raise ValidationError(self.env._("A release reason is required."))

    def write(self, vals):
        raise UserError(self.env._("Funding release records cannot be changed."))

    @api.ondelete(at_uninstall=False)
    def _unlink_retained_release(self):
        raise UserError(self.env._("Funding release records cannot be deleted."))
