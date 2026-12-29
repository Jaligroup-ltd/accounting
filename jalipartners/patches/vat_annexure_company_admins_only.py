"""VAT Annexure Company (myRRA credentials) is for Super Admin and Company Admin only.

The Super Staff sync had copied its old permissions (Accounts User could read it) into Custom
DocPerm, which Frappe uses instead of the doctype's own. Removing them restores the doctype's
permissions; the sync no longer touches it (SUPER_STAFF_BLOCKED_DOCTYPES).
"""

import frappe


def execute():
	frappe.db.delete("Custom DocPerm", {"parent": "VAT Annexure Company"})
	frappe.clear_cache(doctype="VAT Annexure Company")
