"""SALES sheet: one row per fiscalised (EBM) Sales Invoice.

Amounts follow the EBM receipt (see huza_ebm): tax-inclusive amount per line, then VAT per tax code
from the group total, so the annexure equals what RRA already received from EBM.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import flt

from jalipartners.huza_ebm import TAX_RATE, inclusive_line_amount, inclusive_tax
from jalipartners.vat_annexure.common import (
    Column, SheetResult, amount, clean_text, rra_date, tin_or_blank, warn_duplicates,
)

SHEET = "SALES"  # sheet name in the RRA workbook
LABEL = "Sales"

# Columns A..K, in sheet order. Limits come from RRA's validator (Module1.proValidate_Sales).
COLUMNS = [
    Column("buyer_tin", "Buyer TIN", "tin"),
    Column("buyer_name", "Buyer Name", max_len=255),
    Column("nature_of_goods", "Nature of Goods", max_len=200),
    Column("invoice_no", "Invoice No (EBM)", "ref", max_len=100, link=True),
    Column("invoice_date", "Invoice Date", "date"),
    Column("total", "Total Sales (VAT excl.)", "amount", headline=True),
    Column("exempt", "Exempted Sales", "amount"),
    Column("zero_rated", "Zero Rated Sales", "amount"),
    Column("exports", "Exports", "amount"),
    Column("taxable", "Taxable Sales", "amount"),
    Column("vat", "VAT", "amount", headline=True),
]

# EBM tax code -> amount column. B is split into taxable (VAT exclusive) + VAT.
# C is "C-Export" in our tax templates, so it goes to Exports; D (non-VAT) has no column of
# its own and is reported with exempted sales.
COLUMN_FOR_CODE = {"A": "exempt", "C": "exports", "D": "exempt"}

_MAX_LEN = {c.field: c.max_len for c in COLUMNS}


def build(company, from_date, to_date):
    frappe.has_permission("Sales Invoice", "read", throw=True)
    if not frappe.db.has_column("Sales Invoice", "custom_ebm_invoice_number"):
        frappe.throw(_(
            "The EBM fields are missing on Sales Invoice. "
            "Ask an administrator to run the jalipartners EBM field patches."))

    invoices = frappe.get_list(  # permission-aware: role and user permissions (company) apply
        "Sales Invoice",
        filters={"company": company, "docstatus": 1, "posting_date": ["between", [from_date, to_date]]},
        fields=[
            "name", "posting_date", "customer", "customer_name", "tax_id", "contact_mobile", "is_return",
            "custom_ebm_invoice_number", "base_total_taxes_and_charges", "base_grand_total",
        ],
        order_by="posting_date asc, name asc",
        limit_page_length=0,
    )
    fiscalised = [si for si in invoices if (si.custom_ebm_invoice_number or "").strip()]

    result = SheetResult(
        rows=[],
        excluded=[
            {
                "doctype": "Sales Invoice",
                "name": si.name,
                "date": si.posting_date,
                "party": si.customer_name,
                "amount": amount(si.base_grand_total),
                "note": _("Return") if si.is_return else "",
            }
            for si in invoices if not (si.custom_ebm_invoice_number or "").strip()
        ],
        excluded_title=_("Not in the annexure: submitted invoices without an EBM invoice number"),
        excluded_help=_("Generate their EBM invoice first (Sales Invoice > Generate EBM Invoice), then view again."),
    )
    result.rows = _rows(company, fiscalised, result.warnings)
    warn_duplicates(result.rows, "invoice_no", "buyer_tin", "invoice_date", result.warnings)
    return result


def _rows(company, invoices, warnings):
    if not invoices:
        return []

    items_by_invoice = {}
    for it in frappe.get_all(
        "Sales Invoice Item",
        filters={"parenttype": "Sales Invoice", "parent": ["in", [si.name for si in invoices]]},
        fields=["parent", "item_name", "qty", "base_net_amount", "item_tax_template", "item_tax_rate"],
        order_by="parent asc, idx asc",
        limit_page_length=0,
    ):
        items_by_invoice.setdefault(it.parent, []).append(it)

    template_codes = _template_codes(company)
    customers = {c.name: c for c in frappe.get_all(
        "Customer",
        filters={"name": ["in", list({si.customer for si in invoices})]},
        fields=["name", "customer_type", "tax_id", "mobile_no"],
    )}

    return [
        _row(si, items_by_invoice.get(si.name, []), template_codes, customers.get(si.customer), warnings)
        for si in invoices
    ]


def _buyer_tin(si, customer, warnings):
    """Company: its TIN. Individual: its TIN if it has one, else the last 9 digits of the phone
    (07xx xxx xxx -> 7xxxxxxxx), the same rule huza_ebm uses for the EBM receipt."""
    customer = customer or frappe._dict()
    raw_tin = si.tax_id or customer.tax_id
    if customer.customer_type != "Individual" or len(re.sub(r"\D", "", raw_tin or "")) == 9:
        return tin_or_blank(raw_tin, si.name, warnings)

    phone = re.sub(r"\D", "", si.contact_mobile or customer.mobile_no or "")[-9:]
    if len(phone) == 9 and phone.startswith("7"):
        return phone
    message = _(
        "Individual customer {0} has no valid mobile number (07...); buyer TIN left blank on their invoices."
    ).format(si.customer_name)
    if message not in warnings:  # once per customer, not once per invoice
        warnings.append(message)
    return ""


def _row(si, lines, template_codes, customer, warnings):
    # Same rule as the EBM payload: tax rows with an amount mean line amounts exclude tax.
    # "!= 0", not "> 0": on credit notes the tax is negative.
    exclusive = flt(si.base_total_taxes_and_charges) != 0

    gross_by_code = {}
    for line in lines:
        code = template_codes.get(line.item_tax_template) if line.item_tax_template else None
        if not code:
            code = "B" if _line_vat_rate(line) else "A"
            warnings.append(_(
                "{0}: item '{1}' has no EBM tax template (A/B/C/D); reported as {2}."
            ).format(si.name, line.item_name, code))
        _unit, gross = inclusive_line_amount(line.base_net_amount, line.qty, TAX_RATE[code], exclusive)
        gross_by_code[code] = flt(gross_by_code.get(code, 0) + gross, 2)

    amounts = dict.fromkeys(("total", "exempt", "zero_rated", "exports", "taxable", "vat"), 0.0)
    for code, gross in gross_by_code.items():
        if code == "B":
            vat = inclusive_tax(gross, TAX_RATE["B"])
            amounts["vat"] = vat
            amounts["taxable"] = flt(gross - vat, 2)
        else:
            column = COLUMN_FOR_CODE[code]
            amounts[column] = flt(amounts[column] + gross, 2)
    amounts["total"] = flt(
        amounts["exempt"] + amounts["zero_rated"] + amounts["exports"] + amounts["taxable"], 2)

    return {
        "_doctype": "Sales Invoice",
        "_name": si.name,
        "buyer_tin": _buyer_tin(si, customer, warnings),
        "buyer_name": clean_text(si.customer_name, _MAX_LEN["buyer_name"]),
        "nature_of_goods": clean_text(", ".join(dict.fromkeys(l.item_name for l in lines if l.item_name)),
                                      _MAX_LEN["nature_of_goods"]),
        "invoice_no": clean_text(si.custom_ebm_invoice_number, _MAX_LEN["invoice_no"]),
        "invoice_date": rra_date(si.posting_date),
        **amounts,
    }


def _template_codes(company):
    """Item Tax Template name -> EBM tax code, read from titles such as 'B-Tax' or 'A-Exempt'."""
    codes = {}
    for t in frappe.get_all("Item Tax Template", filters={"company": company}, fields=["name", "title"]):
        m = re.match(r"\s*([A-D])\s*-", t.title or t.name)
        if m:
            codes[t.name] = m.group(1)
    return codes


def _line_vat_rate(line):
    try:
        rates = json.loads(line.item_tax_rate or "{}")
    except ValueError:
        return 0
    return max((flt(r) for r in rates.values()), default=0)
