from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from jalipartners.jalipartners_app.doctype.vat_annexure_company.vat_annexure_company import (
	company_payload,
	validate_unique_company_tin,
)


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


def settings_lookup(by_company=None, by_tin=None):
	"""Make the duplicate checks find another VAT Annexure Settings document."""
	get_value = frappe.db.get_value

	def fake(doctype, filters=None, *args, **kwargs):
		if doctype == "VAT Annexure Company" and isinstance(filters, dict):
			return by_company if "company" in filters else by_tin
		return get_value(doctype, filters, *args, **kwargs)

	return mock.patch.object(frappe.db, "get_value", side_effect=fake)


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

	def test_the_app_gets_the_name_of_the_selected_company(self):
		company = frappe.get_all("Company", pluck="name", limit=1)[0]
		expected = frappe.db.get_value("Company", company, "company_name")

		self.assertEqual(company_payload(vat_company(company=company))["name"], expected)

	def test_a_tin_used_by_another_company_is_refused(self):
		with settings_lookup(by_tin="Other Company"):
			with self.assertRaisesRegex(frappe.ValidationError, "already used by"):
				vat_company().validate()

	def test_a_company_with_settings_cannot_get_a_second_one(self):
		with settings_lookup(by_company="other-settings"):
			with self.assertRaisesRegex(frappe.ValidationError, "already has VAT Annexure Settings"):
				vat_company().validate()

	def test_two_companies_cannot_have_the_same_tax_id(self):
		existing = frappe.get_all("Company", pluck="name", limit=1)[0]
		frappe.db.set_value("Company", existing, "tax_id", "101 999 888")
		company = frappe.get_doc({"doctype": "Company", "company_name": "TIN Twin", "tax_id": "101999888"})
		company.set("__islocal", True)

		with self.assertRaisesRegex(frappe.ValidationError, "already used by company"):
			validate_unique_company_tin(company)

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
