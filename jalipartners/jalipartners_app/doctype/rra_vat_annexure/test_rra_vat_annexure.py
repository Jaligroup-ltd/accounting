from datetime import date, datetime
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from jalipartners.jalipartners_app.doctype.rra_vat_annexure import rra_vat_annexure
from jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure import (
	create_daily_annexure,
	format_issues,
	period_bounds,
	remote_values,
	to_system_datetime,
)
from jalipartners.vat_annexure_api import VatAnnexureApiError

MODULE = "jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure"


def annexure(**values):
	return frappe.get_doc({"doctype": "RRA VAT Annexure", "company": "Kigali Traders", **values})


GENERATED = {
	"id": 12,
	"status": "generated",
	"fetch": {
		"status": "succeeded",
		"in_progress": False,
		"error": None,
		"started_at": "2026-12-04T09:01:02.000000Z",
		"finished_at": "2026-12-04T09:02:10.000000Z",
		"screenshot_url": None,
	},
	"summary": {
		"sales": {
			"rows_read": 3,
			"rows": 2,
			"totals": {"total_sales": 1000.0, "taxable_sales": 847.46, "vat": 152.54},
		},
		"purchases": {"rows_read": 1, "rows": 1, "totals": {"amount_excluding_vat": 500.0, "vat": 90.0}},
	},
	"issue_count": 1,
	"issues": [{"sheet": "sales", "row": 5, "column": "Invoice date", "message": "Required."}],
	"generated_at": "2026-12-04T09:02:09.000000Z",
}


class TestRRAVATAnnexure(FrappeTestCase):
	def test_maps_a_generated_annexure(self):
		with mock.patch(
			"jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure.to_system_datetime",
			side_effect=lambda value: value,
		):
			values = remote_values(GENERATED)

		self.assertEqual(values["remote_id"], 12)
		self.assertEqual(values["status"], "Generated")
		self.assertEqual(values["fetch_status"], "Succeeded")
		self.assertEqual(values["sales_rows"], 2)
		self.assertEqual(values["taxable_sales"], 847.46)
		self.assertEqual(values["sales_vat"], 152.54)
		self.assertEqual(values["purchase_amount"], 500.0)
		self.assertEqual(values["purchase_vat"], 90.0)
		self.assertEqual(values["issue_count"], 1)
		self.assertEqual(values["issues"], "SALES row 5, Invoice date: Required.")
		self.assertEqual(values["vat_exempted"], 0)
		self.assertEqual(values["vat_exemption_factor"], 0)

	def test_maps_the_vat_exemption_of_a_vat_exempted_company(self):
		data = {
			**GENERATED,
			"vat_exemption": {
				"factor": 0.0019708612119729127,
				"taxable_sales_with_vat": 381818.5,
				"total_sales": 193731805,
				"purchase_vat_before": 1447624.7,
				"purchase_amount_before": 8042359.36,
				"purchase_vat": 2853.07,
				"purchase_amount": 15850.37,
			},
		}
		with mock.patch(
			"jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure.to_system_datetime",
			side_effect=lambda value: value,
		):
			values = remote_values(data)

		self.assertEqual(values["vat_exempted"], 1)
		self.assertAlmostEqual(values["vat_exemption_factor"], 0.0019708612, places=10)
		self.assertEqual(values["purchase_vat_before_factor"], 1447624.7)
		self.assertEqual(values["fetch_finished_at"], "2026-12-04T09:02:10.000000Z")

	def test_maps_a_new_annexure_without_reports(self):
		values = remote_values(
			{"id": 3, "status": "awaiting_reports", "fetch": {"status": None}, "summary": None, "issues": []}
		)

		self.assertEqual(values["status"], "Awaiting Reports")
		self.assertEqual(values["fetch_status"], "")
		self.assertEqual(values["sales_rows"], 0)
		self.assertIsNone(values["issues"])
		self.assertIsNone(values["generated_at"])

	def test_maps_a_failed_fetch(self):
		values = remote_values(
			{
				"id": 3,
				"status": "awaiting_reports",
				"fetch": {
					"status": "failed",
					"error": "login: Invalid TIN or password",
					"screenshot_url": "https://vat.example.com/api/v1/annexures/3/fetch/screenshot",
				},
			}
		)

		self.assertEqual(values["fetch_status"], "Failed")
		self.assertEqual(values["fetch_error"], "login: Invalid TIN or password")
		self.assertTrue(values["fetch_screenshot_url"].endswith("/fetch/screenshot"))

	def test_issues_without_a_column(self):
		self.assertEqual(
			format_issues([{"sheet": "purchases", "row": 2, "column": None, "message": "Duplicate row."}]),
			"PURCHASES row 2: Duplicate row.",
		)

	def test_timestamps_become_naive_system_time(self):
		with mock.patch(
			"jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure.convert_utc_to_system_timezone",
			side_effect=lambda utc: utc,
		):
			value = to_system_datetime("2026-12-04T09:01:02.000000Z")

		self.assertEqual(value, datetime(2026, 12, 4, 9, 1, 2))
		self.assertIsNone(to_system_datetime(None))


class TestPeriod(FrappeTestCase):
	def test_a_month(self):
		self.assertEqual(period_bounds("Monthly", 2028, "February"), (date(2028, 2, 1), date(2028, 2, 29)))

	def test_a_quarter(self):
		self.assertEqual(
			period_bounds("Quarterly", 2026, quarter="Q4 (October - December)"),
			(date(2026, 10, 1), date(2026, 12, 31)),
		)

	def test_the_month_is_required(self):
		with self.assertRaises(frappe.ValidationError):
			period_bounds("Monthly", 2026, None)

	def test_monthly_sets_the_dates(self):
		doc = annexure(period_type="Monthly", period_year=2026, period_month="March")
		doc.flags.period_until = date(2026, 12, 8)
		doc.set_period_dates()

		self.assertEqual((doc.from_date, doc.to_date), (date(2026, 3, 1), date(2026, 3, 31)))

	def test_an_unfinished_period_ends_today(self):
		doc = annexure(period_type="Quarterly", period_year=2026, period_quarter="Q4 (October - December)")
		doc.flags.period_until = date(2026, 12, 8)
		doc.set_period_dates()

		self.assertEqual((doc.from_date, doc.to_date), (date(2026, 10, 1), date(2026, 12, 8)))

	def test_a_future_period_is_refused(self):
		doc = annexure(period_type="Monthly", period_year=2027, period_month="January")
		doc.flags.period_until = date(2026, 12, 8)

		with self.assertRaises(frappe.ValidationError):
			doc.set_period_dates()

	def test_custom_keeps_the_dates(self):
		doc = annexure(period_type="Custom", from_date=date(2026, 11, 5), to_date=date(2026, 11, 20))
		doc.set_period_dates()

		self.assertEqual((doc.from_date, doc.to_date), (date(2026, 11, 5), date(2026, 11, 20)))


class TestDailyAnnexure(FrappeTestCase):
	def test_creates_the_month_up_to_the_day_and_starts_the_fetch(self):
		doc = annexure()
		doc.insert = mock.Mock()
		doc.apply_remote = mock.Mock()
		doc.remote_id = 7
		client = mock.Mock()
		client.fetch_annexure.return_value = {"id": 7}

		with (
			mock.patch(f"{MODULE}.frappe.db.exists", return_value=None) as exists,
			mock.patch(f"{MODULE}.frappe.new_doc", return_value=doc),
			mock.patch(f"{MODULE}.VatAnnexureClient.from_settings", return_value=client),
		):
			self.assertIs(create_daily_annexure("Kigali Traders", date(2026, 12, 7)), doc)

		exists.assert_called_once_with(
			"RRA VAT Annexure",
			{"company": "Kigali Traders", "from_date": date(2026, 12, 1), "to_date": date(2026, 12, 7)},
		)
		self.assertEqual((doc.period_type, doc.period_year, doc.period_month), ("Monthly", 2026, "December"))
		self.assertEqual(doc.auto_created, 1)
		self.assertEqual(doc.flags.period_until, date(2026, 12, 7))
		doc.insert.assert_called_once_with(ignore_permissions=True)
		client.fetch_annexure.assert_called_once_with(7)
		doc.apply_remote.assert_called_once_with({"id": 7})

	def test_the_last_day_of_a_month_makes_the_full_month(self):
		doc = annexure(period_type="Monthly", period_year=2026, period_month="November")
		doc.flags.period_until = date(2026, 11, 30)  # the run of 1 December
		doc.set_period_dates()

		self.assertEqual((doc.from_date, doc.to_date), (date(2026, 11, 1), date(2026, 11, 30)))

	def test_skips_a_period_that_exists(self):
		with mock.patch(f"{MODULE}.frappe.db.exists", return_value="RRA-ANX-2026-00001"):
			self.assertIsNone(create_daily_annexure("Kigali Traders", date(2026, 12, 7)))

	def test_success_deletes_the_earlier_days_of_the_month(self):
		doc = annexure(auto_created=1, from_date=date(2026, 12, 1), to_date=date(2026, 12, 7))
		client = mock.Mock()
		client.delete_annexure.side_effect = [None, VatAnnexureApiError("down", 500)]

		with (
			mock.patch(
				f"{MODULE}.frappe.get_all",
				return_value=[("RRA-ANX-1", 5), ("RRA-ANX-2", 6), ("RRA-ANX-3", None)],
			) as get_all,
			mock.patch(f"{MODULE}.frappe.db.exists", return_value=None),
			mock.patch(f"{MODULE}.frappe.delete_doc") as delete_doc,
			mock.patch(f"{MODULE}.frappe.log_error"),
		):
			doc.delete_superseded(client)

		filters = get_all.call_args.kwargs["filters"]
		self.assertEqual(
			filters,
			{
				"company": "Kigali Traders",
				"auto_created": 1,
				"from_date": date(2026, 12, 1),
				"to_date": ("<", date(2026, 12, 7)),
			},
		)
		self.assertEqual([c.args[0] for c in client.delete_annexure.call_args_list], [5, 6])
		# RRA-ANX-2 stays: the app could not delete it, so the next day retries.
		self.assertEqual([c.args[1] for c in delete_doc.call_args_list], ["RRA-ANX-1", "RRA-ANX-3"])

	def test_refresh_cleans_up_only_after_a_successful_daily_fetch(self):
		for auto_created, remote, cleans in (
			(1, {"id": 7, "status": "generated", "fetch": {"status": "succeeded"}}, True),
			(1, {"id": 7, "status": "awaiting_reports", "fetch": {"status": "failed"}}, False),
			(0, {"id": 7, "status": "generated", "fetch": {"status": "succeeded"}}, False),
		):
			doc = annexure(auto_created=auto_created, remote_id=7, annexure_file="/private/files/x.xlsm")
			doc.check_permission = mock.Mock()
			doc.db_set = lambda values, value=None, **kwargs: doc.update(
				values if isinstance(values, dict) else {values: value}
			)
			doc.delete_superseded = mock.Mock()
			client = mock.Mock()
			client.get_annexure.return_value = remote

			with mock.patch(f"{MODULE}.VatAnnexureClient.from_settings", return_value=client):
				doc.refresh_status()

			self.assertEqual(doc.delete_superseded.called, cleans, (auto_created, remote))


class TestExistingData(FrappeTestCase):
	"""A new annexure takes data the app already has instead of fetching from RRA."""

	def new(self, **values):
		doc = annexure(remote_id=9, **values)
		doc.db_set = mock.Mock()
		doc.apply_remote = mock.Mock()
		doc._attach_workbook = mock.Mock()
		return doc

	def test_the_same_period_already_generated_is_used_as_is(self):
		doc = self.new()
		client = mock.Mock()
		data = {
			"id": 9,
			"status": "generated",
			"fetch": {"finished_at": "2026-12-01T23:03:00.000000Z"},
			"download_url": "https://vat.example.com/api/v1/annexures/9/download",
			"file_name": "VatAnnexure.xlsm",
		}

		doc.use_existing_data(client, data)

		client.reuse_reports.assert_not_called()
		client.fetch_annexure.assert_not_called()
		self.assertIn("already fetched", doc.db_set.call_args.args[1])
		doc._attach_workbook.assert_called_once_with(
			"VatAnnexure.xlsm", client.download_annexure.return_value
		)

	def test_a_covering_annexure_is_reused(self):
		doc = self.new()
		client = mock.Mock()
		reused = {"id": 9, "status": "generated", "download_url": "u", "file_name": "VatAnnexure.xlsm"}
		client.reuse_reports.return_value = {
			"data": reused,
			"reused_from": {
				"id": 4,
				"period": {"start": "2026-11-01", "end": "2026-11-30"},
				"reports_attached_at": None,
			},
		}

		with mock.patch(f"{MODULE}.frappe.db.get_value", return_value="RRA-ANX-2026-00012"):
			doc.use_existing_data(client, {"id": 9, "status": "awaiting_reports"})

		client.reuse_reports.assert_called_once_with(9)
		client.fetch_annexure.assert_not_called()
		doc.apply_remote.assert_called_once_with(reused)
		self.assertIn("(RRA-ANX-2026-00012)", doc.db_set.call_args.args[1])
		doc._attach_workbook.assert_called_once()

	def test_nothing_to_reuse_waits_for_a_fetch(self):
		doc = self.new()
		client = mock.Mock()
		client.reuse_reports.return_value = None

		doc.use_existing_data(client, {"id": 9, "status": "awaiting_reports"})

		doc.db_set.assert_not_called()
		doc._attach_workbook.assert_not_called()

	def test_the_daily_job_never_reuses(self):
		doc = self.new(auto_created=1, tin="101234567", from_date="2026-12-01", to_date="2026-12-07")
		doc.use_existing_data = mock.Mock()
		client = mock.Mock()

		with mock.patch(f"{MODULE}.VatAnnexureClient.from_settings", return_value=client):
			doc.after_insert()

		doc.use_existing_data.assert_not_called()

	def test_cleanup_keeps_an_app_annexure_shared_with_a_manual_one(self):
		doc = annexure(auto_created=1, from_date=date(2026, 12, 1), to_date=date(2026, 12, 7))
		client = mock.Mock()

		with (
			mock.patch(f"{MODULE}.frappe.get_all", return_value=[("RRA-ANX-1", 5)]),
			mock.patch(f"{MODULE}.frappe.db.exists", return_value="RRA-ANX-7"),
			mock.patch(f"{MODULE}.frappe.delete_doc") as delete_doc,
		):
			doc.delete_superseded(client)

		client.delete_annexure.assert_not_called()
		delete_doc.assert_called_once()
