"""Controller for RRA VAT Annexure: one company's annexure for a period.

The VAT Annexure app does the work: on insert the annexure is created there; "Fetch from RRA"
makes the app log in to myRRA, download the Sales and Purchase reports and fill RRA's workbook.
The fetch runs in the app's queue (a minute or two), so this document follows it with
refresh_status() (polled by the form, and by the scheduler for forms nobody watches) and attaches
the generated VatAnnexure.xlsm when it is ready.
"""

import base64
from datetime import datetime

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import convert_utc_to_system_timezone, getdate, now_datetime, today

from jalipartners.vat_annexure_api import VatAnnexureClient

STATUS = {"awaiting_reports": "Awaiting Reports", "generated": "Generated"}
FETCH_STATUS = {"queued": "Queued", "running": "Running", "succeeded": "Succeeded", "failed": "Failed"}


class RRAVATAnnexure(Document):
	def validate(self):
		vat_company = frappe.db.get_value(
			"VAT Annexure Company", self.company, ["tin", "enabled"], as_dict=True
		)
		if not vat_company:
			frappe.throw(
				_("Add {0}'s myRRA login in VAT Annexure Company first.").format(frappe.bold(self.company))
			)
		if not vat_company.enabled:
			frappe.throw(_("{0} is disabled in VAT Annexure Company.").format(frappe.bold(self.company)))
		self.tin = vat_company.tin

		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To Date must be on or after From Date."))
		if getdate(self.to_date) > getdate(today()):
			frappe.throw(_("To Date cannot be in the future."))

		duplicate = frappe.db.exists(
			"RRA VAT Annexure",
			{
				"company": self.company,
				"from_date": self.from_date,
				"to_date": self.to_date,
				"name": ("!=", self.name),
			},
		)
		if duplicate:
			frappe.throw(
				_("{0} already has an annexure for this period: {1}").format(
					frappe.bold(self.company),
					frappe.get_desk_link("RRA VAT Annexure", duplicate, show_title_with_name=True),
				)
			)

	def after_insert(self):
		data = VatAnnexureClient.from_settings().create_annexure(self.tin, self.from_date, self.to_date)
		self.apply_remote(data)

	@frappe.whitelist()
	def fetch_from_rra(self):
		"""Ask the app to download the reports from myRRA (in its queue)."""
		self.check_permission("write")
		self._ensure_remote()
		self.apply_remote(VatAnnexureClient.from_settings().fetch_annexure(self.remote_id))

	@frappe.whitelist()
	def refresh_status(self):
		"""Read the annexure from the app; attach the workbook once it is generated."""
		self.check_permission("read")
		self._ensure_remote()
		client = VatAnnexureClient.from_settings()
		data = client.get_annexure(self.remote_id)
		previous_generated_at = self.generated_at
		self.apply_remote(data)

		if data.get("download_url") and (
			not self.annexure_file or self.generated_at != previous_generated_at
		):
			self._attach_workbook(data["file_name"], client.download_annexure(self.remote_id))

	@frappe.whitelist()
	def get_fetch_screenshot(self):
		"""The myRRA page at the moment the last fetch failed, as a data URL (the app needs the token)."""
		self.check_permission("read")
		if not self.fetch_screenshot_url:
			frappe.throw(_("There is no screenshot for this annexure."))
		png = VatAnnexureClient.from_settings().fetch_screenshot(self.remote_id)
		return "data:image/png;base64," + base64.b64encode(png).decode()

	def apply_remote(self, data):
		"""Copy the app's view of the annexure onto this document."""
		self.db_set(remote_values(data), notify=True)
		self.db_set("last_synced_on", now_datetime(), update_modified=False)

	def _ensure_remote(self):
		if not self.remote_id:
			frappe.throw(_("This annexure was not created in the VAT Annexure app."))

	def _attach_workbook(self, file_name, content):
		for old in frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": self.doctype,
				"attached_to_name": self.name,
				"attached_to_field": "annexure_file",
			},
			pluck="name",
		):
			frappe.delete_doc("File", old, ignore_permissions=True)

		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": self.doctype,
				"attached_to_name": self.name,
				"attached_to_field": "annexure_file",
				"is_private": 1,
				"content": content,
			}
		).insert(ignore_permissions=True)

		self.db_set("annexure_file", file.file_url, update_modified=False)


def remote_values(data):
	"""Field values of an RRA VAT Annexure from the API's annexure resource."""
	fetch = data.get("fetch") or {}
	summary = data.get("summary") or {}
	sales = summary.get("sales") or {}
	purchases = summary.get("purchases") or {}
	sales_totals = sales.get("totals") or {}
	purchase_totals = purchases.get("totals") or {}

	return {
		"remote_id": data["id"],
		"status": STATUS.get(data.get("status"), "Awaiting Reports"),
		"fetch_status": FETCH_STATUS.get(fetch.get("status"), ""),
		"fetch_error": fetch.get("error"),
		"fetch_started_at": to_system_datetime(fetch.get("started_at")),
		"fetch_finished_at": to_system_datetime(fetch.get("finished_at")),
		"fetch_screenshot_url": fetch.get("screenshot_url"),
		"sales_rows": sales.get("rows") or 0,
		"total_sales": sales_totals.get("total_sales") or 0,
		"taxable_sales": sales_totals.get("taxable_sales") or 0,
		"sales_vat": sales_totals.get("vat") or 0,
		"purchase_rows": purchases.get("rows") or 0,
		"purchase_amount": purchase_totals.get("amount_excluding_vat") or 0,
		"purchase_vat": purchase_totals.get("vat") or 0,
		"issue_count": data.get("issue_count") or 0,
		"issues": format_issues(data.get("issues") or []),
		"generated_at": to_system_datetime(data.get("generated_at")),
	}


def format_issues(issues):
	lines = []
	for issue in issues:
		where = f"{issue.get('sheet', '').upper()} row {issue.get('row')}"
		if issue.get("column"):
			where += f", {issue['column']}"
		lines.append(f"{where}: {issue.get('message')}")
	return "\n".join(lines) or None


def to_system_datetime(value):
	"""An ISO 8601 UTC timestamp from the API as a naive datetime in the system timezone."""
	if not value:
		return None
	utc = datetime.fromisoformat(value.replace("Z", "+00:00"))
	return convert_utc_to_system_timezone(utc).replace(tzinfo=None)


def refresh_in_progress():
	"""Scheduler: follow fetches whose form nobody has open (every few minutes)."""
	if not frappe.db.get_single_value("VAT Annexure Settings", "enabled"):
		return

	for name in frappe.get_all(
		"RRA VAT Annexure",
		filters={"fetch_status": ("in", ["Queued", "Running"]), "remote_id": ("is", "set")},
		pluck="name",
	):
		try:
			frappe.get_doc("RRA VAT Annexure", name).refresh_status()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(frappe.get_traceback(), f"RRA VAT Annexure refresh failed: {name}")
