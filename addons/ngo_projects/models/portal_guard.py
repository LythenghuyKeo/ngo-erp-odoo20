"""Disable external sharing of NGO projects without altering ordinary projects."""

from odoo import api, models
from odoo.exceptions import AccessError, UserError


def _is_ngo_task(task):
    # This classification read selects authorization; no privileged data escapes.
    return bool(task.sudo().project_id.is_ngo_project)


class ProjectPortalGuard(models.Model):
    _inherit = "project.project"

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            values = dict(vals)
            ngo = values.get("is_ngo_project", self.env.context.get("default_is_ngo_project"))
            if ngo:
                if values.get("access_token", self.env.context.get("default_access_token")):
                    raise AccessError(self.env._("NGO projects cannot use portal access tokens."))
                privacy = values.get(
                    "privacy_visibility",
                    self.env.context.get("default_privacy_visibility", "followers"),
                )
                if privacy in {"portal", "invited_users"}:
                    raise AccessError(
                        self.env._("NGO projects cannot be shared with portal users.")
                    )
                values.update(access_token=False, privacy_visibility=privacy)
            prepared.append(values)
        projects = super().create(prepared)
        projects.filtered("is_ngo_project")._clear_ngo_portal_tokens()
        return projects

    def write(self, vals):
        ngo = self.sudo().filtered("is_ngo_project")
        converting = bool(vals.get("is_ngo_project"))
        values = dict(vals)
        if ngo or converting:
            if values.get("access_token"):
                raise AccessError(self.env._("NGO projects cannot use portal access tokens."))
            if values.get("privacy_visibility") in {"portal", "invited_users"}:
                raise AccessError(self.env._("NGO projects cannot be shared with portal users."))
        if converting:
            values.update(access_token=False)
            values.setdefault("privacy_visibility", "followers")
        result = super().write(values)
        if converting:
            self.filtered("is_ngo_project")._clear_ngo_portal_tokens()
        return result

    def _clear_ngo_portal_tokens(self):
        if not self:
            return
        # Conversion can retain task tokens minted while the project was ordinary.
        # Privilege is limited to clearing these credentials; no records are returned.
        projects = self.sudo()
        super(ProjectPortalGuard, projects).write({"access_token": False})
        tasks = (
            self.env["project.task"]
            .sudo()
            .with_context(active_test=False)
            .search([("project_id", "in", self.ids)])
        )
        if tasks:
            super(TaskPortalGuard, tasks).write({"access_token": False})

    def _portal_ensure_token(self):
        self.ensure_one()
        if self.sudo().is_ngo_project:
            return ""
        return super()._portal_ensure_token()

    def get_portal_url(
        self,
        suffix=None,
        report_type=None,
        download=None,
        query_string=None,
        anchor=None,
        share_token=True,
    ):
        self.ensure_one()
        if self.sudo().is_ngo_project:
            share_token = False
        return super().get_portal_url(
            suffix=suffix,
            report_type=report_type,
            download=download,
            query_string=query_string,
            anchor=anchor,
            share_token=share_token,
        )

    def _check_project_sharing_access(self):
        self.ensure_one()
        if self.sudo().is_ngo_project:
            # The native sharing route initially browses with sudo. Explicitly
            # restore the original UID's privileges before checking eligibility.
            caller = self.with_user(self.env.uid)
            if caller.env.user.share or not caller.has_access("read"):
                return False
        return super()._check_project_sharing_access()

    @api.model
    def action_share(self):
        targets = self.browse(self.env.context.get("active_id")) if not self else self
        if targets.sudo().filtered("is_ngo_project"):
            targets.check_access("read")
            raise UserError(self.env._("NGO projects use internal role-based access only."))
        return super().action_share()


class TaskPortalGuard(models.Model):
    _inherit = "project.task"

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            values = dict(vals)
            project = self.env["project.project"].browse(
                values.get("project_id", self.env.context.get("default_project_id"))
            )
            if not project:
                parent = self.browse(
                    values.get("parent_id", self.env.context.get("default_parent_id"))
                )
                project = parent.sudo().project_id
            if project.sudo().is_ngo_project:
                if values.get("access_token", self.env.context.get("default_access_token")):
                    raise AccessError(self.env._("NGO tasks cannot use portal access tokens."))
                values["access_token"] = False
            prepared.append(values)
        tasks = super().create(prepared)
        ngo_tasks = tasks.filtered(_is_ngo_task)
        if ngo_tasks:
            # Covers native default/computed project assignment as well as direct links.
            super(TaskPortalGuard, ngo_tasks.sudo()).write({"access_token": False})
        return tasks

    def write(self, vals):
        values = dict(vals)
        target = self.env["project.project"].browse(values.get("project_id"))
        ngo = self.filtered(_is_ngo_task)
        target_ngo = bool(target.sudo().is_ngo_project)
        if (ngo or target_ngo) and values.get("access_token"):
            raise AccessError(self.env._("NGO tasks cannot use portal access tokens."))
        if target_ngo:
            values["access_token"] = False
        return super().write(values)

    def _portal_ensure_token(self):
        self.ensure_one()
        if _is_ngo_task(self):
            return ""
        return super()._portal_ensure_token()

    def get_portal_url(
        self,
        suffix=None,
        report_type=None,
        download=None,
        query_string=None,
        anchor=None,
        share_token=True,
    ):
        self.ensure_one()
        if _is_ngo_task(self):
            share_token = False
        return super().get_portal_url(
            suffix=suffix,
            report_type=report_type,
            download=download,
            query_string=query_string,
            anchor=anchor,
            share_token=share_token,
        )

    @api.model
    def action_share(self):
        targets = self.browse(self.env.context.get("active_id")) if not self else self
        if targets.filtered(_is_ngo_task):
            targets.check_access("read")
            raise UserError(self.env._("NGO tasks use internal role-based access only."))
        return super().action_share()
