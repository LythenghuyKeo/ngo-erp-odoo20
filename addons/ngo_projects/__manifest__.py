{
    "name": "NGO Projects",
    "summary": "Company-scoped NGO projects and traceable grant funding allocations",
    "version": "20.0.1.4.0",
    "category": "Services/Project",
    "license": "LGPL-3",
    "depends": ["project", "ngo_grants"],
    "data": [
        "security/project_security.xml",
        "security/ir.access.csv",
        "views/project_views.xml",
        "views/allocation_views.xml",
        "views/grant_views.xml",
        "views/budget_views.xml",
        "views/adjustment_views.xml",
    ],
    "installable": True,
    "application": True,
}
