{
    "name": "NGO Reporting",
    "summary": "Read-only NGO grant budget overview",
    "version": "20.0.1.0.0",
    "category": "Nonprofit",
    "license": "LGPL-3",
    "depends": [
        "ngo_grants",
        "ngo_projects",
        "ngo_procurement",
    ],
    "data": [
        "security/ir.access.csv",
        "views/grant_budget_overview_views.xml",
    ],
    "installable": True,
    "application": False,
}
