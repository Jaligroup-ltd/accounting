"""Shared by every annexure sheet: column definitions, the result shape, filters, RRA text rules."""

import re
from dataclasses import asdict, dataclass, field

import frappe
from frappe import _
from frappe.utils import flt, getdate

from jalipartners.utils import get_user_permitted_company


@dataclass
class Column:
    """One column of an annexure sheet, in sheet order (A, B, C...).

    kind decides how the value is written to the workbook and shown on the page:
      text   - string (cleaned, max_len)        tin    - 9-digit TIN as a number, or blank
      ref    - invoice number: number if all digits, else text
      date   - text dd/mm/yyyy (what RRA's validator expects)
      amount - number, 2 decimals, totalled on the page
    """
    field: str
    label: str
    kind: str = "text"
    max_len: int = 0
    link: bool = False      # show as a link to the row's source document
    headline: bool = False  # show the total in the page summary


@dataclass
class SheetResult:
    """What a sheet builder returns: rows in sheet order plus what the user must check."""
    rows: list
    excluded: list = field(default_factory=list)  # {doctype, name, date, party, amount, note}
    excluded_title: str = ""                      # heading for the excluded list
    excluded_help: str = ""                       # what to do about them
    warnings: list = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


def check_filters(company, from_date, to_date):
    """Validate the page filters and the user's access. Returns (from_date, to_date) as strings."""
    if not company or not frappe.db.exists("Company", company):
        frappe.throw(_("Select a valid company."))
    if not (from_date and to_date):
        frappe.throw(_("Select both a From Date and a To Date."))
    from_date, to_date = getdate(from_date), getdate(to_date)
    if from_date > to_date:
        frappe.throw(_("From Date must be on or before To Date."))

    allowed = get_user_permitted_company()
    if allowed and allowed != company:
        frappe.throw(_("You can only view the VAT annexure of {0}.").format(allowed), frappe.PermissionError)
    return str(from_date), str(to_date)


def clean_text(value, max_len=0):
    """Plain single-line text the RRA validator and its pipe-delimited text file accept."""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).replace("|", "/")
    text = re.sub(r"\s+", " ", text).strip()
    if max_len and len(text) > max_len:
        text = text[: max_len - 3].rstrip() + "..."
    return text


def tin_or_blank(raw, docname, warnings):
    """9-digit TIN, or "" (RRA's macro then fills 999999999). Warns when a TIN is set but invalid."""
    tin = re.sub(r"\D", "", raw or "")
    if len(tin) == 9:
        return tin
    if (raw or "").strip():
        warnings.append(_("{0}: TIN '{1}' is not 9 digits; left blank.").format(docname, raw))
    return ""


def rra_date(value):
    return getdate(value).strftime("%d/%m/%Y")


def amount(value):
    return flt(value, 2)


def warn_duplicates(rows, ref_field, tin_field, date_field, warnings):
    """RRA's Validate rejects the file when TIN + invoice number + invoice date repeat."""
    seen = {}
    for r in rows:
        key = (r[tin_field], r[ref_field], r[date_field])
        if key in seen:
            warnings.append(_(
                "{0} and {1} share invoice number {2} on {3}; RRA's Validate will reject the file."
            ).format(seen[key], r["_name"], r[ref_field], r[date_field]))
        else:
            seen[key] = r["_name"]
