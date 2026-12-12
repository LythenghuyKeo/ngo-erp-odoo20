{
    "name": "NGO Procurement",
    "summary": "NGO procurement and financial commitment integration",
    "version": "20.0.1.4.0",
    "category": "Nonprofit",
    "license": "AGPL-3",
    "depends": [
        "purchase",
        "account",
        "ngo_expenses",
        "ngo_projects",
    ],
    "data": [
        "security/ir.access.csv",
        "views/expense_request_views.xml",
        "views/purchase_order_views.xml",
    ],
    "installable": True,
    "application": False,
}
