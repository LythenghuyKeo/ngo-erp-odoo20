"""Keep grant documents private while retaining native parent-record authorization."""

from odoo import api, models
from odoo.exceptions import ValidationError


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    @api.constrains("res_model", "res_id", "public", "access_token")
    def _check_grant_document(self):
        for attachment in self.filtered(lambda item: item.res_model == "ngo.grant"):
            if not attachment.res_id:
                raise ValidationError(self.env._("Save the grant before uploading documents."))
            if attachment.public or attachment.access_token:
                raise ValidationError(self.env._("Grant agreement documents must remain private."))

    @api.constrains("res_model", "type", "raw", "file_size")
    def _check_grant_document_file(self):
        for attachment in self.filtered(lambda item: item.res_model == "ngo.grant"):
            # Odoo writes the file after ORM create/constraints. Its server-computed size
            # is available here; opening raw content would precede the filestore write.
            if attachment.type != "binary" or not attachment.file_size:
                raise ValidationError(self.env._("Upload a non-empty grant agreement file."))

    def write(self, vals):
        if "db_datas" in vals:
            self.check_access("write")
            if vals.get("res_model") == "ngo.grant" or self.filtered(
                lambda item: item.res_model == "ngo.grant"
            ):
                # Native raw writes recompute metadata; direct storage-column writes do not.
                raise ValidationError(self.env._("Replace grant documents by uploading a file."))
        if {"res_model", "res_id"} & vals.keys():
            self.check_access("write")
            for attachment in self.filtered(lambda item: item.res_model == "ngo.grant"):
                if (
                    vals.get("res_model", attachment.res_model) != attachment.res_model
                    or vals.get("res_id", attachment.res_id) != attachment.res_id
                ):
                    raise ValidationError(
                        self.env._(
                            "Grant documents cannot be moved. Remove and upload the file instead."
                        )
                    )
        return super().write(vals)

    def _can_return_content(self, field_name=None, access_token=None):
        # Inspect only the linked model under sudo, as native downloads do. This ensures
        # even legacy public/token-shared grant files must pass current grant read access.
        if self.sudo().with_context(prefetch_fields=False).res_model == "ngo.grant":
            self.check_access("read")
        return super()._can_return_content(field_name, access_token)
