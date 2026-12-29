"""Controller for VAT Annexure Company: a company's RRA login (one document per Company).

The Company field picks one of the accounting software's companies and can be changed later
(the document is not named after it). Each company and each TIN can have one document only.

Saving it creates or updates the company in the VAT Annexure app, which needs the portal (myRRA
or EBM2), the TIN, the EBM2 user name (EBM2 only) and the password to download the company's reports. The password uses the Password fieldtype, so
it is encrypted in __Auth and only read back (get_password) to send it to the app.
"""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from jalipartners.vat_annexure_api import VatAnnexureClient


class VATAnnexureCompany(Document):
	def validate(self):
		other = frappe.db.get_value(
			"VAT Annexure Company", {"company": self.company, "name": ("!=", self.name or "")}
		)
		if other:
			frappe.throw(_("{0} already has VAT Annexure Settings.").format(frappe.bold(self.company)))

		previous = self.get_doc_before_save()
		if not self.tin or (previous and previous.company != self.company):
			self.tin = frappe.db.get_value("Company", self.company, "tax_id") or self.tin

		self.tin = normalize_tin(self.tin)
		if not re.fullmatch(r"\d{9}", self.tin):
			frappe.throw(_("The TIN must be 9 digits."))

		other = frappe.db.get_value(
			"VAT Annexure Company", {"tin": self.tin, "name": ("!=", self.name or "")}, "company"
		)
		if other:
			frappe.throw(
				_("TIN {0} is already used by {1}. Each TIN can be used by one company only.").format(
					self.tin, frappe.bold(other)
				)
			)

		self.ebm2_username = (self.ebm2_username or "").strip() or None
		if self.rra_portal == "EBM2" and not self.ebm2_username:
			frappe.throw(_("Enter the EBM2 user name to download reports from the EBM2 portal."))

		if self.is_new() and not self.rra_password:
			frappe.throw(_("Enter the company's RRA password."))

	def on_update(self):
		if integration_enabled():
			self.sync()

	def sync(self, client=None):
		"""Create or update the company in the VAT Annexure app, addressed by TIN."""
		client = client or VatAnnexureClient.from_settings()
		data = company_payload(self)

		existing_tin = self.synced_tin or self.tin
		if client.find_company(existing_tin):
			client.update_company(existing_tin, data)
		else:
			client.create_company(data)

		self.db_set({"synced_tin": self.tin, "synced_on": now_datetime(), "sync_error": None})


def company_payload(doc):
	return {
		"name": frappe.db.get_value("Company", doc.company, "company_name") or doc.company,
		"tin": doc.tin,
		"rra_password": doc.get_password("rra_password", raise_exception=False) or None,
		"status": "active" if doc.enabled else "inactive",
		"vat_exempted": bool(doc.vat_exempted),
		"rra_portal": "ebm2" if doc.rra_portal == "EBM2" else "myrra",
		"ebm2_username": doc.ebm2_username if doc.rra_portal == "EBM2" else None,
	}


def normalize_tin(tin):
	return re.sub(r"\s+", "", tin or "")


def validate_unique_company_tin(doc, method=None):
	"""Company doc event: two companies cannot have the same Tax ID (TIN)."""
	tin = normalize_tin(doc.tax_id)
	if not tin or not (doc.is_new() or doc.has_value_changed("tax_id")):
		return

	other = frappe.db.sql(
		"""select name from `tabCompany` where replace(tax_id, ' ', '') = %s and name != %s limit 1""",
		(tin, doc.name or ""),
	)
	if other:
		frappe.throw(
			_("TIN {0} is already used by company {1}. Each company must have its own TIN.").format(
				tin, frappe.bold(other[0][0])
			)
		)


def integration_enabled():
	return bool(frappe.db.get_single_value("VAT Annexure Connection", "enabled"))
