import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    """Add custom_ebm_invoice_id to Sales Invoice and remove custom_ebm_invoice_sdc_id (no longer used).
    Safe to run more than once."""
    create_custom_fields({
        "Sales Invoice": [
            {
                "fieldname": "custom_ebm_invoice_id",
                "label": "EBM Invoice ID",
                "fieldtype": "Data",
                "insert_after": "custom_ebm_invoice_number",
                "read_only": 1,
                "no_copy": 1,
                "allow_on_submit": 1,
            }
        ]
    })

    name = frappe.db.get_value(
        "Custom Field", {"dt": "Sales Invoice", "fieldname": "custom_ebm_invoice_sdc_id"})
    if name:
        frappe.delete_doc("Custom Field", name, force=True)

    frappe.clear_cache(doctype="Sales Invoice")
