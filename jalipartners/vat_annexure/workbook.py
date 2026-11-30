"""Write rows into RRA's VAT annexure workbook (data/VatAnnexure.xlsm) without breaking its macros.

Only the XML of the filled sheets is rewritten. Every other part of the zip (VBA, the ActiveX
"Validate" buttons, sheet protection, untouched sheets) is copied byte for byte. openpyxl is not
used because it drops the ActiveX controls and data-validation extensions.
"""

import os
import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import frappe
from frappe import _
from frappe.utils import flt

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "VatAnnexure.xlsm")
TEMPLATE_LAST_ROW = 1206  # every data sheet in the template is pre-formatted down to this row

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def build_workbook(sheets):
    """Bytes of the template with each sheet filled from row 2.

    sheets: {sheet name in the workbook: (columns, rows)}; columns are common.Column in sheet order.
    """
    with zipfile.ZipFile(TEMPLATE) as src:
        replaced = {}
        for sheet_name, (columns, rows) in sheets.items():
            path = _sheet_part(src, sheet_name)
            replaced[path] = _fill_sheet(src.read(path).decode("utf-8"), columns, rows).encode("utf-8")

        out = BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                data = replaced.get(info.filename) or src.read(info)
                dst.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def _sheet_part(zf, sheet_name):
    """Zip path of a worksheet, resolved from workbook.xml and its relationships."""
    workbook = ElementTree.fromstring(zf.read("xl/workbook.xml"))
    rels = ElementTree.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    for sheet in workbook.iter(f"{{{MAIN_NS}}}sheet"):
        if sheet.get("name") == sheet_name:
            rid = sheet.get(f"{{{REL_NS}}}id")
            for rel in rels.iter(f"{{{PKG_REL_NS}}}Relationship"):
                if rel.get("Id") == rid:
                    target = rel.get("Target")
                    return target.lstrip("/") if target.startswith("/") else "xl/" + target
    frappe.throw(_("The VAT annexure template has no {0} sheet.").format(sheet_name))


def _fill_sheet(xml, columns, rows):
    start = xml.index("<sheetData>") + len("<sheetData>")
    end = xml.index("</sheetData>")
    template_rows = {
        int(m.group(1)): m.group(0)
        for m in re.finditer(r'<row r="(\d+)"[^>]*?(?:/>|>.*?</row>)', xml[start:end], re.S)
    }
    letters = [_col_letter(i) for i in range(len(columns))]
    styles = _column_styles(template_rows.get(2, ""), letters)

    last_row = max(TEMPLATE_LAST_ROW, max(template_rows, default=1), len(rows) + 1)
    parts = [template_rows[1]] if 1 in template_rows else []
    for r in range(2, last_row + 1):
        if r - 2 < len(rows):
            parts.append(_row_xml(r, rows[r - 2], columns, letters, styles))
        elif r in template_rows:
            parts.append(template_rows[r])

    xml = xml[:start] + "".join(parts) + xml[end:]
    return re.sub(r'<dimension ref="A1:([A-Z]+)\d+"/>',
                  lambda m: f'<dimension ref="A1:{m.group(1)}{last_row}"/>', xml, count=1)


def _col_letter(i):
    return chr(ord("A") + i)  # annexure sheets have at most 14 columns


def _column_styles(row2_xml, letters):
    """Cell style per column from the template's first data row (unlocked; text format for dates)."""
    found = dict(re.findall(r'<c r="([A-Z]+)2" s="(\d+)"', row2_xml))
    default = found.get("A") or "0"
    return {col: found.get(col, default) for col in letters}


def _row_xml(r, row, columns, letters, styles):
    cells = []
    for col, column in zip(letters, columns):
        ref, style, value = f"{col}{r}", styles[col], row.get(column.field)
        kind = column.kind
        if kind == "amount":
            cells.append(f'<c r="{ref}" s="{style}"><v>{_number(value)}</v></c>')
        elif value in (None, ""):
            cells.append(f'<c r="{ref}" s="{style}"/>')
        elif kind == "tin" or (kind == "ref" and re.fullmatch(r"[1-9]\d{0,14}", str(value))):
            cells.append(f'<c r="{ref}" s="{style}"><v>{int(value)}</v></c>')
        else:  # text, including the dd/mm/yyyy date
            cells.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">'
                         f'{escape(str(value))}</t></is></c>')
    return f'<row r="{r}" spans="1:{len(columns)}" x14ac:dyDescent="0.3">{"".join(cells)}</row>'


def _number(value):
    value = flt(value, 2)
    return str(int(value)) if value == int(value) else f"{value:.2f}"
