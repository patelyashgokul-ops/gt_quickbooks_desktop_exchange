{
    "name": "QuickBooks Desktop Exchange",
    "summary": "Manage company connections, reference mappings and audited exchange queues",
    "description": """
Configure company-specific connections, approve verified reference mappings
and investigate exchange exceptions. Read-only Web Connector discovery.
Invoice and payment preflight and verification. Live financial dispatch is disabled.

`Schedule Demo - QuickBooks Desktop Exchange <mailto:patelyash.gokul@gmail.com?subject=Schedule%20Demo%20-%20QuickBooks%20Desktop%20Exchange>`_
""",
    "version": "20.0.1.0.0",
    "category": "Accounting/Accounting",
    "author": "Golok Technology",
    "support": "patelyash.gokul@gmail.com",
    "license": "OPL-1",
    "price": 219.00,
    "currency": "USD",
    "depends": ["account", "mail"],
    "data": ["security/groups.xml", "security/ir.access.csv",
             "views/exchange.xml", "views/invoices.xml", "views/payments.xml","views/operations.xml"],
    "assets": {"web.assets_backend": ["gt_quickbooks_desktop_exchange/static/src/dashboard.*"]},
    "application": True,
    "installable": True,
    "auto_install": False,
}

