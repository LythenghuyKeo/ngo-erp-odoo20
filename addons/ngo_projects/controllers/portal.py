"""NGO records require user access even when a native portal token is supplied."""

from odoo.addons.project.controllers.portal import ProjectCustomerPortal
from odoo.http import request


class NgoProjectPortal(ProjectCustomerPortal):
    def _document_check_access(self, model_name, document_id, access_token=None):
        if model_name in {"project.project", "project.task"}:
            document = request.env[model_name].with_user(request.env.uid).browse(document_id)
            # Native portal access falls back to a sudo token comparison after a
            # denied read. Read only the NGO classification with sudo, then check
            # the original caller before that fallback can return privileged data.
            metadata = document.sudo()
            ngo = (
                metadata.is_ngo_project
                if model_name == "project.project"
                else metadata.project_id.is_ngo_project
            )
            if ngo:
                document.check_access("read")
        return super()._document_check_access(model_name, document_id, access_token)
