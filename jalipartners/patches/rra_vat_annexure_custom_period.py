"""RRA VAT Annexures made before the period type existed keep their dates as a Custom period."""

import frappe


def execute():
	frappe.db.sql(
		"""update `tabRRA VAT Annexure` set period_type = 'Custom'
		where ifnull(period_year, 0) = 0"""
	)
