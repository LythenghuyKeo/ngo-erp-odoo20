{
    "name": "NGO Projects and Funding",
    "summary": "NGO projects and approved grant funding allocations",
    "author": "NGO ERP contributors",
    "version": "20.0.1.0.0",
    "category": "Services/Project",
    "license": "LGPL-3",
    "depends": ["project", "ngo_grants", "mail"],
    "data": [
        "security/project_security.xml",
        "security/ir.access.csv",
        "views/allocation_views.xml",
        "views/project_views.xml",
        "views/grant_views.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "installable": True,
    "application": True,
}
