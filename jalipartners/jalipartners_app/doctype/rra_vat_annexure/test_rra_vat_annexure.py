from datetime import datetime
from unittest import mock

from frappe.tests.utils import FrappeTestCase

from jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure import (
	format_issues,
	remote_values,
	to_system_datetime,
)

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
