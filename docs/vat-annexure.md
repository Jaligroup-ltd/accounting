# VAT Annexure (RRA e-tax)

Desk page **VAT Annexure** (`/app/vat-annexure`, also under Accounting > Tax Masters and the
Accounting shortcuts) fills RRA's VAT annexure workbook from ERPNext.

- **View** shows one sheet (the **Sheet** selector) for a company and period, with checks.
- **Export** downloads the workbook (`.xlsm`) with **every implemented sheet** filled for that period.
  Sheets without rows stay as in RRA's template.
- In Excel: enable macros, then click RRA's **Validate** button on each filled sheet to produce the
  e-tax text file (`Sales_Ver_1.1.txt`, ...).

| Sheet                                                                      | Status                                         |
| -------------------------------------------------------------------------- | ---------------------------------------------- |
| SALES                                                                      | Implemented (`vat_annexure/sales.py`)          |
| PURCHASES                                                                  | Not yet. See [Adding a sheet](#adding-a-sheet) |
| VAT IMPORTATION, DEDUCTIBLE VAT REVERSE, VAT Retained, VAT PETROLEUM STOCK | Not planned                                    |

After pulling: `bench --site <site> migrate` (creates the Page and the workspace links).

## Code layout

```
jalipartners/
  data/VatAnnexure.xlsm          RRA's unmodified template (v1.1). Replace when RRA publishes a new one
  vat_annexure/
    __init__.py                  SHEETS registry + whitelisted API (get_sheets, get_annexure,
                                 get_export_summary, download_annexure)
    common.py                    Column, SheetResult, filters + permissions, RRA text/TIN/date rules
    workbook.py                  writes rows into any sheet of the template (generic)
    sales.py                     SALES sheet: columns + build()
  jalipartners_app/page/vat_annexure/   the page; generic, renders whatever columns the server sends
  setup/workspace_links.py       adds the page to the Accounting workspace on every migrate
```

`huza_ebm.py` exposes `inclusive_line_amount` / `inclusive_tax`, shared with `sales.py` so annexure
amounts equal the EBM receipts.

## Adding a sheet

Example: PURCHASES (columns: Supplier TIN, Supplier Name, Nature of Goods/Services, Invoice No (SDC ID),
Invoice Date, Amount without VAT, VAT; same validator rules as SALES).

1. Create `vat_annexure/purchases.py` with:

   ```python
   SHEET = "PURCHASES"          # exact sheet name in the workbook
   LABEL = "Purchases"          # shown in the page's Sheet selector
   COLUMNS = [                  # sheet order A, B, C...
       Column("supplier_tin", "Supplier TIN", "tin"),
       Column("supplier_name", "Supplier Name", max_len=255),
       Column("nature_of_goods", "Nature of Goods/Services", max_len=200),
       Column("invoice_no", "Invoice No (SDC ID)", "ref", max_len=100, link=True),
       Column("invoice_date", "Invoice Date", "date"),
       Column("amount", "Amount without VAT", "amount", headline=True),
       Column("vat", "VAT", "amount", headline=True),
   ]

   def build(company, from_date, to_date) -> SheetResult:
       frappe.has_permission("Purchase Invoice", "read", throw=True)
       ...  # one dict per row: the COLUMNS fields, plus "_doctype"/"_name" for the link column
   ```

2. Register it in `vat_annexure/__init__.py`: `SHEETS = {m.SHEET: m for m in (sales, purchases)}`.

That's all: the page selector, table, totals, export summary and the workbook writer pick it up.
Use the helpers in `common.py` (`clean_text`, `tin_or_blank`, `rra_date`, `amount`,
`warn_duplicates`) so values pass RRA's validator. Put documents that are left out in
`SheetResult.excluded` (with `excluded_title` / `excluded_help`) so the page lists them.

Column kinds (how values are written and shown):

| kind     | Workbook                                                        | Page                                                  |
| -------- | --------------------------------------------------------------- | ----------------------------------------------------- |
| `text`   | inline string, cleaned (`\|` → `/`, one line, cut at `max_len`) | text                                                  |
| `tin`    | number, or blank                                                | text                                                  |
| `ref`    | number when all digits, else text                               | text, link to the source document if `link=True`      |
| `date`   | text `dd/mm/yyyy` (RRA's validator requires it)                 | text                                                  |
| `amount` | number, 2 decimals                                              | currency; totalled; in the summary if `headline=True` |

## SALES sheet

### Which invoices

- Submitted Sales Invoices of the company with `posting_date` in the period. Credit notes are included with negative amounts.
- Only invoices with an **EBM invoice number** (`custom_ebm_invoice_number`) are rows. The others are listed under "Not in the annexure" so they can be fiscalised first.

### Columns

| Col | Field                   | Source                                                                                             |
| --- | ----------------------- | -------------------------------------------------------------------------------------------------- |
| A   | Buyer TIN               | Company: invoice `tax_id`, else Customer `tax_id`. Individual: its TIN if 9 digits, else the last 9 digits of the mobile number (`0788123456` → `788123456`; invoice `contact_mobile`, else Customer `mobile_no`), same as the EBM receipt. Blank when none is valid (RRA's macro then fills 999999999) |
| B   | Buyer name              | `customer_name`                                                                                    |
| C   | Nature of goods         | Distinct item names, comma-separated, max 200 characters                                           |
| D   | Invoice no              | `custom_ebm_invoice_number`                                                                        |
| E   | Invoice date            | `posting_date`, text `dd/mm/yyyy`                                                                  |
| F   | Total sales (VAT excl.) | G + H + I + J                                                                                      |
| G   | Exempted sales          | Tax code **A** and **D** lines                                                                     |
| H   | Zero-rated sales        | Always 0 (no separate zero-rated code)                                                             |
| I   | Exports                 | Tax code **C** (`C-Export`) lines                                                                  |
| J   | Taxable sales           | Tax code **B** lines, VAT excluded                                                                 |
| K   | VAT                     | VAT on tax code **B** lines                                                                        |

A line's tax code is the first letter of its Item Tax Template title (`A-Exempt`, `B-Tax`, `C-Export`,
`D-Non VAT`, from `ebm_tax_setup.py`). Without one, the line is reported as B if its tax rate is
above 0, otherwise A, with a warning. Change the code-to-column mapping in `COLUMN_FOR_CODE` (`sales.py`).

### Amounts

Same rules as the EBM receipt sent to Huza:

1. Tax-inclusive line amount: if the invoice has tax rows with an amount (positive, or negative on a
   credit note), `base_net_amount` excludes tax and 18% is added to B lines; otherwise it already includes it.
2. VAT per invoice = (sum of B inclusive amounts) x 18 / 118, rounded to 2 decimals. Taxable = inclusive − VAT.

Amounts are in company currency. Per invoice, F + K equals the grand total.

### Checks shown on the page

- TIN set but not 9 digits (left blank).
- Lines without an EBM tax template.
- Same TIN + invoice number + date twice (RRA's Validate rejects the file).

## The workbook writer

`workbook.py` rewrites only the XML of the filled sheets and copies every other part of the zip byte
for byte: the VBA project, the ActiveX Validate buttons, sheet protection and the other sheets.
openpyxl is not used because it drops ActiveX controls and data-validation extensions. Rows start at
row 2; the template pre-formats rows 2 to 1206 and more rows get the same cell styles. Text is written
as inline strings, so `sharedStrings.xml` is untouched.

## Permissions

Page roles: System Manager, Accounts Manager, Accounts User, Super Admin, Super Staff, Company Admin,
Company Staff. Each sheet reads its documents with `frappe.get_list` (role and user permissions apply)
and checks read permission on its doctype. Users tied to one company (`utils.get_user_permitted_company`)
can only request that company.
