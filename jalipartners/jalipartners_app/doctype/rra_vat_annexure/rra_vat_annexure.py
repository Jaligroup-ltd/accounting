"""Controller for RRA VAT Annexure: one company's annexure for a period.

The VAT Annexure app does the work: on insert the annexure is created there; "Fetch from RRA"
makes the app log in to myRRA, download the Sales and Purchase reports and fill RRA's workbook.
The fetch runs in the app's queue (a minute or two), so this document follows it with
refresh_status() (polled by the form, and by the scheduler for forms nobody watches) and attaches
the generated VatAnnexure.xlsm when it is ready.

Before anyone fetches, a new annexure takes data the app already has: the same period's annexure
(for example the daily job's full month), or the reports of an annexure whose period covers it.
"Fetch from RRA" always downloads fresh reports.

The period is a month, a quarter or custom dates. A daily job (create_daily_annexures) keeps an
up-to-date annexure of the current month for every company: each day's replaces the previous
day's once its fetch succeeds, and the last one of each month (the full month) is kept.
"""

import base64
from datetime import date, datetime

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import (
	add_days,
	cint,
	convert_utc_to_system_timezone,
	format_datetime,
	formatdate,
	get_first_day,
	get_last_day,
	getdate,
	now_datetime,
	today,
)

from jalipartners.vat_annexure_api import VatAnnexureApiError, VatAnnexureClient

STATUS = {"awaiting_reports": "Awaiting Reports", "generated": "Generated"}
FETCH_STATUS = {"queued": "Queued", "running": "Running", "succeeded": "Succeeded", "failed": "Failed"}
MONTHS = [
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
]


class RRAVATAnnexure(Document):
	def validate(self):
		if self.is_new():
			self.set_period_dates()

		vat_company = frappe.db.get_value(
			"VAT Annexure Company", {"company": self.company}, ["tin", "enabled"], as_dict=True
		)
		if not vat_company:
			frappe.throw(
				_("Add {0}'s myRRA login in VAT Annexure Settings first.").format(frappe.bold(self.company))
			)
		if not vat_company.enabled:
			frappe.throw(_("{0} is disabled in VAT Annexure Settings.").format(frappe.bold(self.company)))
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
				# The daily job's annexures don't block one made by hand: it takes their data.
				"auto_created": 0,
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
		client = VatAnnexureClient.from_settings()
		data = client.create_annexure(self.tin, self.from_date, self.to_date)
		self.apply_remote(data)

		if not self.auto_created:  # the daily job always fetches fresh data
			self.use_existing_data(client, data)

	def use_existing_data(self, client, data):
		"""Fill a new annexure from data the app already has, so nobody needs to fetch from RRA.

		The app returns the existing annexure when it already has this exact period; otherwise it is
		asked to reuse the reports of an annexure whose period covers this one.
		"""
		if data.get("status") == "generated":
			fetched = to_system_datetime(
				(data.get("fetch") or {}).get("finished_at") or data.get("generated_at")
			)
			source = _("This period was already fetched on {0}.").format(format_datetime(fetched))
		else:
			reused = client.reuse_reports(self.remote_id)
			if not reused:
				return  # nothing covers it: Fetch from RRA
			data = reused["data"]
			self.apply_remote(data)
			source = reused_from_message(reused["reused_from"])

		self.db_set(
			"data_source",
			source + " " + _("Click Fetch Again from RRA to download the latest data."),
			update_modified=False,
		)
		self._sync_workbook(client, data, previous_generated_at=None)

	@frappe.whitelist()
	def fetch_from_rra(self):
		"""Ask the app to download the reports from myRRA (in its queue)."""
		self.check_permission("write")
		self._ensure_remote()
		self.apply_remote(VatAnnexureClient.from_settings().fetch_annexure(self.remote_id))
		self.db_set("data_source", None, update_modified=False)

	@frappe.whitelist()
	def refresh_status(self):
		"""Read the annexure from the app; attach the workbook once it is generated."""
		self.check_permission("read")
		self._ensure_remote()
		client = VatAnnexureClient.from_settings()
		data = client.get_annexure(self.remote_id)
		previous_generated_at = self.generated_at
		self.apply_remote(data)
		self._sync_workbook(client, data, previous_generated_at)

		if self.auto_created and self.status == "Generated" and self.fetch_status == "Succeeded":
			self.delete_superseded(client)

	@frappe.whitelist()
	def get_fetch_screenshot(self):
		"""The myRRA page at the moment the last fetch failed, as a data URL (the app needs the token)."""
		self.check_permission("read")
		if not self.fetch_screenshot_url:
			frappe.throw(_("There is no screenshot for this annexure."))
		png = VatAnnexureClient.from_settings().fetch_screenshot(self.remote_id)
		return "data:image/png;base64," + base64.b64encode(png).decode()

	def set_period_dates(self):
		"""From and To Date of a Monthly or Quarterly period. An unfinished period ends today.

		flags.period_until replaces today (the daily job stops at yesterday).
		"""
		if self.period_type == "Custom":
			return
		start, end = period_bounds(
			self.period_type, cint(self.period_year), self.period_month, self.period_quarter
		)
		until = getdate(self.flags.period_until or today())
		if start > until:
			frappe.throw(_("This period has not started yet."))
		self.from_date, self.to_date = start, min(end, until)

	def delete_superseded(self, client):
		"""Delete the daily job's earlier annexures of this month (here and in the app)."""
		for name, remote_id in frappe.get_all(
			"RRA VAT Annexure",
			filters={
				"company": self.company,
				"auto_created": 1,
				"from_date": self.from_date,
				"to_date": ("<", self.to_date),
			},
			fields=["name", "remote_id"],
			as_list=True,
		):
			# Someone's own annexure of the same period shares it in the app: keep it there.
			shared = remote_id and frappe.db.exists(
				"RRA VAT Annexure", {"remote_id": remote_id, "name": ("!=", name), "auto_created": 0}
			)
			if remote_id and not shared:
				try:
					client.delete_annexure(remote_id)
				except VatAnnexureApiError:
					# Kept; the next successful day deletes it.
					frappe.log_error(frappe.get_traceback(), f"RRA VAT Annexure cleanup failed: {name}")
					continue
			frappe.delete_doc("RRA VAT Annexure", name, ignore_permissions=True, force=True)

	def apply_remote(self, data):
		"""Copy the app's view of the annexure onto this document."""
		self.db_set(remote_values(data), notify=True)
		self.db_set("last_synced_on", now_datetime(), update_modified=False)

	def _sync_workbook(self, client, data, previous_generated_at):
		"""Attach the generated workbook when there is none yet or it was regenerated."""
		if data.get("download_url") and (
			not self.annexure_file or self.generated_at != previous_generated_at
		):
			self._attach_workbook(data["file_name"], client.download_annexure(self.remote_id))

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


def period_bounds(period_type, year, month=None, quarter=None):
	"""First and last day of a Monthly (month name) or Quarterly ("Q1 ...") period."""
	if not year:
		frappe.throw(_("Select the year."))
	if period_type == "Monthly":
		if month not in MONTHS:
			frappe.throw(_("Select the month."))
		first_month, months = MONTHS.index(month) + 1, 1
	elif period_type == "Quarterly":
		if not quarter or quarter[:2] not in ("Q1", "Q2", "Q3", "Q4"):
			frappe.throw(_("Select the quarter."))
		first_month, months = (int(quarter[1]) - 1) * 3 + 1, 3
	else:
		frappe.throw(_("Unknown period: {0}").format(period_type))

	start = date(year, first_month, 1)
	return start, getdate(get_last_day(date(year, first_month + months - 1, 1)))


def reused_from_message(reused_from):
	"""Where reused reports came from, for the Data Source field."""
	period = reused_from["period"]
	source = frappe.db.get_value("RRA VAT Annexure", {"remote_id": reused_from["id"]}, "name")
	message = _("Taken from the reports of {0} to {1}").format(
		formatdate(period["start"]), formatdate(period["end"])
	)
	if source:
		message += f" ({source})"
	attached = to_system_datetime(reused_from.get("reports_attached_at"))
	if attached:
		message += ", " + _("downloaded on {0}").format(format_datetime(attached))
	return message + "."


def remote_values(data):
	"""Field values of an RRA VAT Annexure from the API's annexure resource."""
	fetch = data.get("fetch") or {}
	summary = data.get("summary") or {}
	sales = summary.get("sales") or {}
	purchases = summary.get("purchases") or {}
	sales_totals = sales.get("totals") or {}
	purchase_totals = purchases.get("totals") or {}
	exemption = data.get("vat_exemption") or {}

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
		"vat_exempted": 1 if exemption else 0,
		"vat_exemption_factor": exemption.get("factor") or 0,
		"purchase_vat_before_factor": exemption.get("purchase_vat_before") or 0,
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
	if not frappe.db.get_single_value("VAT Annexure Connection", "enabled"):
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


def create_daily_annexures():
	"""Scheduler (daily): this month's annexure up to yesterday for every enabled company.

	On the 1st, yesterday is the last day of the previous month, so that run makes the full month,
	which is kept: the next ones belong to the new month.
	"""
	if not frappe.db.get_single_value("VAT Annexure Connection", "enabled"):
		return

	day = getdate(add_days(today(), -1))
	for company in frappe.get_all("VAT Annexure Company", filters={"enabled": 1}, pluck="company"):
		try:
			create_daily_annexure(company, day)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(frappe.get_traceback(), f"Daily RRA VAT Annexure failed: {company}")


def create_daily_annexure(company, day):
	"""Create and start fetching the annexure of day's month up to day; None if it exists."""
	if frappe.db.exists(
		"RRA VAT Annexure", {"company": company, "from_date": get_first_day(day), "to_date": day}
	):
		return None

	doc = frappe.new_doc("RRA VAT Annexure")
	doc.update(
		{
			"company": company,
			"period_type": "Monthly",
			"period_year": day.year,
			"period_month": MONTHS[day.month - 1],
			"auto_created": 1,
		}
	)
	doc.flags.period_until = day
	doc.insert(ignore_permissions=True)
	doc.apply_remote(VatAnnexureClient.from_settings().fetch_annexure(doc.remote_id))
	return doc
