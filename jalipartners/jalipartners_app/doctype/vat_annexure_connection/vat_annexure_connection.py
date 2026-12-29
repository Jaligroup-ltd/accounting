"""Connection to the VAT Annexure Automation app (see jalipartners.vat_annexure_api)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from jalipartners.vat_annexure_api import VatAnnexureApiError, VatAnnexureClient


class VATAnnexureConnection(Document):
	def validate(self):
		if self.api_url:
			self.api_url = self.api_url.strip().rstrip("/")
			if not self.api_url.startswith(("https://", "http://")):
				frappe.throw(_("The API URL must start with https://"))


@frappe.whitelist()
def test_connection():
	"""Call the API's /me with the saved URL and token; report who the token acts as."""
	frappe.only_for(("System Manager", "Super Admin"))

	try:
		me = VatAnnexureClient.from_settings().me()
	except VatAnnexureApiError as error:
		_set_status(_("Failed: {0}").format(str(error)))
		raise

	if not me["can"]["manage_companies"] or not me["can"]["prepare_annexures"]:
		message = _(
			"Connected as {0} ({1}), but this role cannot add companies or prepare annexures. "
			"Give the token to an Accountant or Admin user of the VAT Annexure app."
		).format(me["name"], me["role"])
		_set_status(message)
		frappe.throw(message)

	message = _("Connected as {0} ({1}).").format(me["name"], me["role"])
	_set_status(message)
	return message


def _set_status(message):
	frappe.db.set_single_value(
		"VAT Annexure Connection", "connection_status", f"{now_datetime():%Y-%m-%d %H:%M} — {message}"
	)
	# The status must be kept even when the request then fails (test_connection re-raises).
	frappe.db.commit()  # nosemgrep
