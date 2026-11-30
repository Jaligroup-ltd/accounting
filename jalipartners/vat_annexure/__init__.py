"""RRA VAT Annexure: fill RRA's macro workbook (data/VatAnnexure.xlsm) from ERPNext.

One module per workbook sheet, registered in SHEETS. Each module defines:
    SHEET    the sheet name in the workbook ("SALES", "PURCHASES", ...)
    LABEL    the name shown on the page
    COLUMNS  list of common.Column, in sheet order (A, B, C...)
    build(company, from_date, to_date) -> common.SheetResult

The page (jalipartners_app/page/vat_annexure) renders any sheet from COLUMNS, so a new sheet
needs no JS. To add PURCHASES: write purchases.py with the four names above and add it to SHEETS.
"""

import re
from dataclasses import asdict

import frappe
from frappe import _
from frappe.utils import flt

from jalipartners.vat_annexure import sales
from jalipartners.vat_annexure.common import check_filters
from jalipartners.vat_annexure.workbook import build_workbook

SHEETS = {m.SHEET: m for m in (sales,)}  # add purchases here


@frappe.whitelist()
def get_sheets():
    """Sheets the page can show, in workbook order."""
    return [{"value": name, "label": _(m.LABEL)} for name, m in SHEETS.items()]


@frappe.whitelist()
def get_annexure(sheet, company, from_date, to_date):
    """One sheet's rows for the page, with its column definitions, totals and checks."""
    module = _module(sheet)
    from_date, to_date = check_filters(company, from_date, to_date)
    result = module.build(company, from_date, to_date)
    return {
        "sheet": sheet,
        "label": _(module.LABEL),
        "currency": frappe.get_cached_value("Company", company, "default_currency"),
        "columns": [dict(asdict(c), label=_(c.label)) for c in module.COLUMNS],
        "totals": {c.field: flt(sum(flt(r.get(c.field)) for r in result.rows), 2)
                   for c in module.COLUMNS if c.kind == "amount"},
        **result.as_dict(),
    }


@frappe.whitelist()
def get_export_summary(company, from_date, to_date):
    """Row count per sheet that Export would write (the page checks this before downloading)."""
    from_date, to_date = check_filters(company, from_date, to_date)
    return [{"sheet": name, "label": _(m.LABEL), "rows": len(m.build(company, from_date, to_date).rows)}
            for name, m in SHEETS.items()]


@frappe.whitelist()
def download_annexure(company, from_date, to_date):
    """The RRA workbook (.xlsm) with every implemented sheet filled for the period.
    Sheets without rows are left as in the template."""
    from_date, to_date = check_filters(company, from_date, to_date)
    filled = {}
    for name, module in SHEETS.items():
        rows = module.build(company, from_date, to_date).rows
        if rows:
            filled[name] = (module.COLUMNS, rows)
    if not filled:
        frappe.throw(_("Nothing to export for this period."))

    abbr = frappe.get_cached_value("Company", company, "abbr") or company
    frappe.response["filename"] = "VAT_Annexure_{0}_{1}_{2}.xlsm".format(
        re.sub(r"[^A-Za-z0-9-]+", "_", abbr), from_date, to_date)
    frappe.response["filecontent"] = build_workbook(filled)
    frappe.response["content_type"] = "application/vnd.ms-excel.sheet.macroEnabled.12"
    frappe.response["type"] = "download"


def _module(sheet):
    if sheet not in SHEETS:
        frappe.throw(_("Unknown annexure sheet: {0}").format(sheet))
    return SHEETS[sheet]
