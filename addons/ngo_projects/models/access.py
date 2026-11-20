"""Role checks shared by the NGO Project framework adapters."""

from odoo.exceptions import AccessError

NGO_VIEWER = "ngo_projects.group_ngo_project_viewer"
NGO_MANAGER = "ngo_projects.group_ngo_project_manager"
FUNDING_APPROVER = "ngo_projects.group_funding_approver"


def is_ngo_manager(env):
    return env.user.has_group(NGO_MANAGER)


def is_funding_approver(env):
    return env.user.has_group(FUNDING_APPROVER)


def check_funding_approver(env):
    if not is_funding_approver(env):
        raise AccessError(env._("Only Funding Approvers can decide or amend funding."))
