"""Controller for VAT Annexure Company: a company's RRA login (one document per Company).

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
		if not self.tin:
			self.tin = frappe.db.get_value("Company", self.company, "tax_id")

		self.tin = re.sub(r"\s+", "", self.tin or "")
		if not re.fullmatch(r"\d{9}", self.tin):
			frappe.throw(_("The TIN must be 9 digits."))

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
		"name": doc.company,
		"tin": doc.tin,
		"rra_password": doc.get_password("rra_password", raise_exception=False) or None,
		"status": "active" if doc.enabled else "inactive",
		"vat_exempted": bool(doc.vat_exempted),
		"rra_portal": "ebm2" if doc.rra_portal == "EBM2" else "myrra",
		"ebm2_username": doc.ebm2_username if doc.rra_portal == "EBM2" else None,
	}


def integration_enabled():
	return bool(frappe.db.get_single_value("VAT Annexure Connection", "enabled"))


@frappe.whitelist()
def sync_now(name):
	doc = frappe.get_doc("VAT Annexure Company", name)
	doc.check_permission("write")
	doc.sync()
	return doc.synced_on
