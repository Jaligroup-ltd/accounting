import frappe


def execute():
	"""Fill the new Company Name of existing VAT Annexure Companies with their ERPNext company's name."""
	frappe.db.sql(
		"""
		update `tabVAT Annexure Company` vac
		join `tabCompany` c on c.name = vac.company
		set vac.company_name = c.company_name
		where ifnull(vac.company_name, '') = ''
		"""
	)
