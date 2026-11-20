"""Native portal tokens and collaborator routes cannot bypass NGO user access."""

from urllib.parse import urlparse
from uuid import uuid4

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .common import FundingCase


@tagged("post_install", "-at_install")
class TestProjectPortal(FundingCase, HttpCase):
    def _ngo_records_with_legacy_tokens(self):
        project = self._project(code="NGO11-PORTAL", name="NGO11 confidential project")
        task = self._model("project.task", self.manager).create(
            {"name": "NGO11 confidential task", "project_id": project.id}
        )
        project_token, task_token = uuid4().hex, uuid4().hex
        self.env.flush_all()
        # Reproduce tokens stored before conversion/upgrade. Public model guards
        # deliberately reject this state; the HTTP boundary must still protect it.
        self.env.cr.execute(
            "UPDATE project_project SET access_token = %s, privacy_visibility = %s WHERE id = %s",
            [project_token, "portal", project.id],
        )
        self.env.cr.execute(
            "UPDATE project_task SET access_token = %s WHERE id = %s", [task_token, task.id]
        )
        project.invalidate_recordset(["access_token", "privacy_visibility"])
        task.invalidate_recordset(["access_token"])
        return project, task, project_token, task_token

    def _assert_portal_redirect_denied(self, path):
        response = self.url_open(path, allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertEqual(urlparse(response.headers["Location"]).path.rstrip("/"), "/my")
        self.assertNotIn("NGO11 confidential", response.text)

    def test_portal_when_public_supplies_stored_project_or_task_tokens_denies_access(self):
        project, task, project_token, task_token = self._ngo_records_with_legacy_tokens()
        self.authenticate(None, None)
        for path in (
            f"/my/projects/{project.id}?access_token={project_token}",
            f"/my/projects/{project.id}/task/{task.id}?access_token={project_token}",
            f"/my/tasks/{task.id}?access_token={task_token}",
        ):
            with self.subTest(path=path.split("?")[0]):
                self._assert_portal_redirect_denied(path)

    def test_portal_when_native_admin_supplies_stored_token_still_requires_ngo_role(self):
        project, task, project_token, task_token = self._ngo_records_with_legacy_tokens()
        self.authenticate(self.native_admin.login, self.native_admin.login)
        self._assert_portal_redirect_denied(
            f"/my/projects/{project.id}?access_token={project_token}"
        )
        self._assert_portal_redirect_denied(f"/my/tasks/{task.id}?access_token={task_token}")

    def test_sharing_when_portal_is_existing_collaborator_denies_backend_route(self):
        project, task, project_token, task_token = self._ngo_records_with_legacy_tokens()
        self.env["project.collaborator"].create(
            {
                "project_id": project.id,
                "partner_id": self.portal.partner_id.id,
                "access_mode": "view",
            }
        )
        self.assertFalse(project.with_user(self.portal).sudo()._check_project_sharing_access())
        self.assertFalse(
            project.with_user(self.native_admin).sudo()._check_project_sharing_access()
        )
        self.authenticate(self.portal.login, self.portal.login)
        response = self.url_open(
            f"/my/projects/{project.id}/project_sharing", allow_redirects=False
        )
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("NGO11 confidential", response.text)
        self._assert_portal_redirect_denied(
            f"/my/projects/{project.id}?access_token={project_token}"
        )
        self._assert_portal_redirect_denied(f"/my/tasks/{task.id}?access_token={task_token}")

    def test_portal_when_ordinary_project_or_task_has_valid_token_keeps_native_access(self):
        project = self.env["project.project"].create(
            {"name": "NGO11 ordinary public project", "privacy_visibility": "portal"}
        )
        task = self.env["project.task"].create(
            {"name": "NGO11 ordinary public task", "project_id": project.id}
        )
        project_token = uuid4().hex
        project.write({"access_token": project_token})
        task_token = task._portal_ensure_token()
        self.assertTrue(project_token)
        self.assertTrue(task_token)
        self.authenticate(None, None)
        for path, expected in (
            (f"/my/projects/{project.id}?access_token={project_token}", project.name),
            (f"/my/tasks/{task.id}?access_token={task_token}", task.name),
        ):
            with self.subTest(path=path.split("?")[0]):
                response = self.url_open(path, allow_redirects=False)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected, response.text)

    def test_tokens_when_supplied_minted_or_defaulted_for_ngo_records_are_rejected(self):
        with self.assertRaises(AccessError):
            self._project(code="NGO11-FORGED", access_token=uuid4().hex)
        model = self._model("project.project", self.manager)
        with self.assertRaises(AccessError):
            model.with_context(default_access_token=uuid4().hex).create(
                {
                    "name": "Forbidden token",
                    "is_ngo_project": True,
                    "ngo_code": "NGO11-CONTEXT-TOKEN",
                    "company_id": self.company_a.id,
                }
            )
        project = self._project(code="NGO11-NO-TOKEN")
        with self.assertRaises(AccessError):
            project.write({"access_token": uuid4().hex})
        with self.assertRaises(AccessError):
            project.write({"privacy_visibility": "portal"})
        with self.assertRaises(AccessError):
            self._model("project.task", self.manager).create(
                {
                    "name": "Forbidden task token",
                    "project_id": project.id,
                    "access_token": uuid4().hex,
                }
            )
        with self.assertRaises(AccessError):
            self._model("project.task", self.manager).with_context(
                default_access_token=uuid4().hex
            ).create({"name": "Forbidden default task token", "project_id": project.id})
        task = self._model("project.task", self.manager).create(
            {"name": "Internal task", "project_id": project.id}
        )
        with self.assertRaises(AccessError):
            task.write({"access_token": uuid4().hex})
        self.assertFalse(project._portal_ensure_token())
        self.assertFalse(task._portal_ensure_token())
        self.assertNotIn("access_token=", project.get_portal_url())
        self.assertNotIn("access_token=", task.get_portal_url())

    def test_conversion_when_ordinary_project_becomes_ngo_clears_project_and_task_tokens(self):
        project = self.env["project.project"].create(
            {
                "name": "Converted portal project",
                "privacy_visibility": "portal",
                "company_id": self.company_a.id,
                "user_id": self.manager.id,
            }
        )
        task = self.env["project.task"].create({"name": "Converted task", "project_id": project.id})
        project.write({"access_token": uuid4().hex})
        self.assertTrue(project.access_token)
        self.assertTrue(task._portal_ensure_token())
        project.write({"is_ngo_project": True, "ngo_code": "NGO11-CONVERTED-PORTAL"})
        self.assertFalse(project.access_token)
        self.assertFalse(task.access_token)
        self.assertEqual(project.privacy_visibility, "followers")
        self.assertFalse(project.with_user(self.portal).sudo()._check_project_sharing_access())
