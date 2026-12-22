from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from jalipartners.jalipartners_app.doctype.vat_annexure_company.vat_annexure_company import company_payload


def vat_company(**values):
	return frappe.get_doc(
		{
			"doctype": "VAT Annexure Company",
			"company": "Kigali Traders",
			"tin": "101234567",
			"rra_password": "secret",
			"enabled": 1,
			**values,
		}
	)


class TestVATAnnexureCompany(FrappeTestCase):
	def test_payload_has_the_password_and_status(self):
		self.assertEqual(
			company_payload(vat_company(enabled=0)),
			{
				"name": "Kigali Traders",
				"tin": "101234567",
				"rra_password": "secret",
				"status": "inactive",
				"vat_exempted": False,
				"rra_portal": "myrra",
				"ebm2_username": None,
			},
		)

	def test_payload_of_an_ebm2_company_has_its_user_name(self):
		payload = company_payload(vat_company(rra_portal="EBM2", ebm2_username="garage01"))

		self.assertEqual(payload["rra_portal"], "ebm2")
		self.assertEqual(payload["ebm2_username"], "garage01")

	def test_a_myrra_company_does_not_send_an_ebm2_user_name(self):
		payload = company_payload(vat_company(rra_portal="myRRA", ebm2_username="garage01"))

		self.assertEqual(payload["rra_portal"], "myrra")
		self.assertIsNone(payload["ebm2_username"])

	def test_an_ebm2_company_needs_a_user_name(self):
		doc = vat_company(rra_portal="EBM2", ebm2_username="  ")

		with self.assertRaises(frappe.ValidationError):
			doc.validate()

	def test_the_app_gets_the_company_name_when_one_is_set(self):
		doc = vat_company(company_name="  WESTERWELLE STARTUP HAUS Ltd ")
		doc.validate()

		self.assertEqual(doc.company_name, "WESTERWELLE STARTUP HAUS Ltd")
		self.assertEqual(company_payload(doc)["name"], "WESTERWELLE STARTUP HAUS Ltd")

	def test_a_blank_company_name_falls_back_to_the_company(self):
		doc = vat_company(company_name=" ")
		doc.validate()

		self.assertEqual(company_payload(doc)["name"], "Kigali Traders")

	def test_the_tin_must_be_nine_digits(self):
		doc = vat_company(tin="1234")

		with self.assertRaises(frappe.ValidationError):
			doc.validate()

	def test_spaces_in_the_tin_are_removed(self):
		doc = vat_company(tin="101 234 567")
		doc.validate()

		self.assertEqual(doc.tin, "101234567")

	def test_a_new_company_needs_the_myrra_password(self):
		doc = vat_company(rra_password=None)
		doc.set("__islocal", True)  # as insert() does before validate

		with self.assertRaises(frappe.ValidationError):
			doc.validate()

	def test_sync_creates_a_company_the_app_does_not_have(self):
		client = mock.Mock()
		client.find_company.return_value = None
		doc = vat_company()

		with mock.patch.object(doc, "db_set") as db_set:
			doc.sync(client)

		client.create_company.assert_called_once_with(company_payload(doc))
		client.update_company.assert_not_called()
		self.assertEqual(db_set.call_args.args[0]["synced_tin"], "101234567")

	def test_sync_updates_the_company_under_its_previous_tin(self):
		client = mock.Mock()
		client.find_company.return_value = {"tin": "109999999"}
		doc = vat_company(synced_tin="109999999")

		with mock.patch.object(doc, "db_set"):
			doc.sync(client)

		client.find_company.assert_called_once_with("109999999")
		client.update_company.assert_called_once_with("109999999", company_payload(doc))
