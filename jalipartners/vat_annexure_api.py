"""Client for the VAT Annexure Automation API (the Laravel app that logs in to myRRA).

The app downloads a company's Sales and Purchase reports from myRRA (EBM) and fills RRA's
official VAT annexure workbook. ERPNext talks to it through its REST API (/api/v1) with a
token created by an admin of that app; the URL and token live in VAT Annexure Connection.

See docs/vat-annexure-api.md.
"""

import frappe
import requests
from frappe import _

TIMEOUT = 30  # seconds per request; fetching from RRA itself runs in the app's queue
DOWNLOAD_TIMEOUT = 120


class VatAnnexureApiError(frappe.ValidationError):
	"""The API refused the request or could not be reached. The message is user-facing."""

	def __init__(self, message, status_code=None):
		super().__init__(message)
		self.status_code = status_code


class VatAnnexureClient:
	def __init__(self, base_url, token):
		self.base_url = base_url.rstrip("/")
		self.token = token

	@classmethod
	def from_settings(cls):
		settings = frappe.get_cached_doc("VAT Annexure Connection")
		if not settings.enabled:
			frappe.throw(_("The VAT Annexure integration is disabled in VAT Annexure Connection."))
		if not settings.api_url:
			frappe.throw(_("Set the API URL in VAT Annexure Connection."))
		token = settings.get_password("api_token", raise_exception=False)
		if not token:
			frappe.throw(_("Set the API token in VAT Annexure Connection."))
		return cls(settings.api_url, token)

	# -- Connection ------------------------------------------------------------------------

	def me(self):
		return self._json("GET", "/me")

	# -- Companies (addressed by TIN) ------------------------------------------------------

	def find_company(self, tin):
		"""The company with this TIN, or None when the app has none."""
		return self._json("GET", f"/companies/{tin}", not_found_ok=True)

	def create_company(self, data):
		return self._json("POST", "/companies", json=data)

	def update_company(self, tin, data):
		return self._json("PATCH", f"/companies/{tin}", json=data)

	# -- Annexures -------------------------------------------------------------------------

	def create_annexure(self, tin, period_start, period_end, fetch=False):
		return self._json(
			"POST",
			"/annexures",
			json={
				"tin": tin,
				"period_start": str(period_start),
				"period_end": str(period_end),
				"fetch": bool(fetch),
			},
		)

	def get_annexure(self, annexure_id):
		return self._json("GET", f"/annexures/{annexure_id}")

	def fetch_annexure(self, annexure_id):
		return self._json("POST", f"/annexures/{annexure_id}/fetch")

	def reuse_reports(self, annexure_id):
		"""Fill the annexure from another one whose reports cover its period (no myRRA login).

		The response body ({"data": annexure, "reused_from": {...}}), or None when none covers it.
		"""
		response = self._request("POST", f"/annexures/{annexure_id}/reuse", not_found_ok=True)
		return response.json() if response is not None else None

	def delete_annexure(self, annexure_id):
		"""Delete the annexure, its reports and workbook in the app. An already deleted one is fine."""
		self._request("DELETE", f"/annexures/{annexure_id}", not_found_ok=True)

	def download_annexure(self, annexure_id):
		"""The filled VatAnnexure.xlsm, as bytes."""
		response = self._request("GET", f"/annexures/{annexure_id}/download", timeout=DOWNLOAD_TIMEOUT)
		return response.content

	def fetch_screenshot(self, annexure_id):
		"""PNG of the myRRA page when the last fetch failed, as bytes."""
		return self._request("GET", f"/annexures/{annexure_id}/fetch/screenshot").content

	# -- Plumbing --------------------------------------------------------------------------

	def _json(self, method, path, **kwargs):
		response = self._request(method, path, **kwargs)
		if response is None or response.status_code == 204:
			return None
		return response.json().get("data")

	def _request(self, method, path, timeout=TIMEOUT, not_found_ok=False, **kwargs):
		"""The response; None for a 404 when not_found_ok. Any other failure is shown and raised."""
		headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
		try:
			response = requests.request(
				method, f"{self.base_url}/api/v1{path}", headers=headers, timeout=timeout, **kwargs
			)
		except requests.exceptions.RequestException:
			fail(
				_("Could not reach the VAT Annexure app at {0}. Check the API URL and try again.").format(
					self.base_url
				)
			)

		if not_found_ok and response.status_code == 404:
			return None
		if response.status_code >= 400:
			fail(error_message(response), response.status_code)

		return response


def fail(message, status_code=None):
	"""Show the message to the user, then raise.

	A plain raise is not enough: the desk only shows messages queued with msgprint, so the save
	would fail silently (the form keeps the user's values and no dialog appears).
	"""
	frappe.msgprint(message, title=_("VAT Annexure app"), indicator="red")
	raise VatAnnexureApiError(message, status_code)


def error_message(response):
	"""A readable message for an error response of the API."""
	try:
		body = response.json()
	except ValueError:
		body = {}

	status = response.status_code
	if status == 401:
		return _("The VAT Annexure app rejected the API token. Check it in VAT Annexure Connection.")
	if status == 403:
		return _("The API token's user is not allowed to do this in the VAT Annexure app.")
	if status == 404:
		return _("Not found in the VAT Annexure app.")
	if status == 429:
		return _("Too many requests to the VAT Annexure app. Wait a minute and try again.")

	errors = body.get("errors") or {}
	if errors:
		return "<br>".join(message for messages in errors.values() for message in messages)

	return body.get("message") or _("The VAT Annexure app returned an error ({0}).").format(status)
