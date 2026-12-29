from unittest import mock

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from jalipartners.vat_annexure_api import VatAnnexureApiError, VatAnnexureClient


def response(status_code=200, body=None, content=b""):
	r = mock.Mock(status_code=status_code, content=content)
	r.json.return_value = body if body is not None else {}
	return r


class TestVatAnnexureClient(FrappeTestCase):
	def setUp(self):
		self.client = VatAnnexureClient("https://vat.example.com/", "1|secret")
		patcher = mock.patch("jalipartners.vat_annexure_api.requests.request")
		self.request = patcher.start()
		self.addCleanup(patcher.stop)
		frappe.local.message_log = []

	def test_sends_the_token_to_the_v1_api(self):
		self.request.return_value = response(200, {"data": {"name": "IAS"}})

		self.assertEqual(self.client.me(), {"name": "IAS"})

		method, url = self.request.call_args.args
		headers = self.request.call_args.kwargs["headers"]
		self.assertEqual((method, url), ("GET", "https://vat.example.com/api/v1/me"))
		self.assertEqual(headers["Authorization"], "Bearer 1|secret")
		self.assertEqual(headers["Accept"], "application/json")

	def test_creates_annexures_with_iso_dates(self):
		self.request.return_value = response(201, {"data": {"id": 7}})

		self.client.create_annexure("101234567", "2026-11-01", "2026-11-30", fetch=True)

		self.assertEqual(
			self.request.call_args.kwargs["json"],
			{"tin": "101234567", "period_start": "2026-11-01", "period_end": "2026-11-30", "fetch": True},
		)

	def test_a_missing_company_is_none(self):
		self.request.return_value = response(404, {"message": "Not found."})

		self.assertIsNone(self.client.find_company("101234567"))
		self.assertEqual(frappe.local.message_log, [])

	def test_validation_errors_are_joined(self):
		self.request.return_value = response(
			422,
			{
				"message": "x",
				"errors": {"tin": ["No active company has this TIN."], "period_end": ["Too late."]},
			},
		)

		with self.assertRaises(VatAnnexureApiError) as raised:
			self.client.create_annexure("101234567", "2026-11-01", "2026-11-30")

		self.assertEqual(str(raised.exception), "No active company has this TIN.<br>Too late.")
		self.assertEqual(raised.exception.status_code, 422)

	def test_errors_are_shown_to_the_user(self):
		# A plain raise fails a desk save silently: the message must be queued with msgprint.
		self.request.return_value = response(422, {"errors": {"tin": ["The TIN has already been taken."]}})

		with self.assertRaises(VatAnnexureApiError):
			self.client.update_company("101234567", {"tin": "109999999"})

		self.assertIn("The TIN has already been taken.", str(frappe.local.message_log))

	def test_a_rejected_token_says_where_to_fix_it(self):
		self.request.return_value = response(401, {"message": "Unauthenticated."})

		with self.assertRaises(VatAnnexureApiError) as raised:
			self.client.me()

		self.assertIn("VAT Annexure Connection", str(raised.exception))

	def test_an_unreachable_app_is_reported(self):
		self.request.side_effect = requests.exceptions.ConnectionError()

		with self.assertRaises(VatAnnexureApiError) as raised:
			self.client.me()

		self.assertIn(
			"Could not reach the VAT Annexure app at https://vat.example.com", str(raised.exception)
		)

	def test_downloads_return_bytes(self):
		self.request.return_value = response(200, content=b"xlsm")

		self.assertEqual(self.client.download_annexure(7), b"xlsm")
		self.assertTrue(self.request.call_args.args[1].endswith("/api/v1/annexures/7/download"))
