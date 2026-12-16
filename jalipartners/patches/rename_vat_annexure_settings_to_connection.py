"""The single with the app's URL and token becomes VAT Annexure Connection.

"VAT Annexure Settings" is now the name users see for VAT Annexure Company (translations/en.csv).
Runs before the model sync, so the stored values move instead of starting empty.
"""

import frappe

OLD, NEW = "VAT Annexure Settings", "VAT Annexure Connection"


def execute():
	if not frappe.db.exists("DocType", OLD) or frappe.db.exists("DocType", NEW):
		return

	frappe.rename_doc("DocType", OLD, NEW, force=True)
	# rename_doc doesn't move a single's passwords (the API token)
	frappe.db.sql("update `__Auth` set doctype = %s, name = %s where doctype = %s", (NEW, NEW, OLD))
	frappe.clear_cache()
