# VAT annexure (VAT Annexure app integration)

> Part of **IAS**. See the [README](../README.md) for the module map, the role
> hierarchy and the conventions every feature here assumes.

Accountants prepare a company's **RRA VAT annexure** from IAS. The work itself is done by the
separate **VAT Annexure Automation** app (Laravel, repo `Jaligroup-ltd/VAT_annexure_automation`,
staging at `https://vatautomationstaging.jalikoi.rw`). That app does three things:

1. Logs in to myRRA with the company's TIN and password.
2. Downloads the EBM **Sales report** and **Purchase report** for the period.
3. Fills RRA's official `VatAnnexure.xlsm` with them.

IAS sends it the company logins and the requests, follows the progress, and attaches the
finished workbook.

```
VAT Annexure Connection (API URL + token)
        │
VAT Annexure Company ── on save ──► POST/PATCH /api/v1/companies/{tin}   (portal, TIN, EBM2 user name, password)
        │
RRA VAT Annexure ── on insert ────► POST /api/v1/annexures               (company + period)
        │          "Fetch from RRA" ► POST /api/v1/annexures/{id}/fetch   (app's queue, 1–2 min)
        │          form polling /    GET  /api/v1/annexures/{id}           (status, totals, issues)
        │          scheduler (2 min)
        └── when generated ────────► GET  /api/v1/annexures/{id}/download → private File attached
```

The app's API is documented in its repo: `docs/api.md`.

## Files

| File | Purpose |
|---|---|
| `vat_annexure_api.py` | `VatAnnexureClient`: HTTP client for `/api/v1`. Every failure becomes a readable `VatAnnexureApiError`. |
| `jalipartners_app/doctype/vat_annexure_connection/` | Single doctype with the URL, the token (Password field) and the **Test Connection** button |
| `jalipartners_app/doctype/vat_annexure_company/` | One record per Company: the **Company** (picked from the accounting software's companies, changeable later; its name is the name in the app), the TIN (unique: one company per TIN), the portal (myRRA or EBM2), the TIN, the EBM2 user name and the password, synced to the app on save |
| `jalipartners_app/doctype/rra_vat_annexure/` | One record per company and period: buttons, polling, totals, issues and the attached `.xlsm` |
| `hooks.py` → `scheduler_events` | `refresh_in_progress` every 2 minutes, for fetches whose form is closed; `create_daily_annexures` at 01:00 |
| `setup/workspace_links.py` | `after_migrate`: adds the three doctypes to **Accounting → Tax Masters** and a **VAT Annexure List** shortcut, and replaces the Stock card on **Home** with **VAT & Tax**. ERPNext resets its workspaces on migrate, so they are re-added every time. Menu labels: RRA VAT Annexure → *VAT Annexure List*, VAT Annexure Company → *VAT Annexure Settings*, VAT Annexure Connection keeps its name. |

## The DocTypes

Users see one name for each page, in the menu, the page title and the search bar:

| DocType (code, URL) | Name shown |
|---|---|
| RRA VAT Annexure | **VAT Annexure List** for the list, **VAT Annexure** for one document |
| VAT Annexure Company | **VAT Annexure Settings** |
| VAT Annexure Connection | **VAT Annexure Connection** |

The first two names come from `translations/en.csv`, so they apply to users whose language is
English. `rra_vat_annexure_list.js` sets the list title and `public/js/vat_annexure_search.js`
drops the "List" that Frappe's search adds to "VAT Annexure Settings". VAT Annexure Connection was
called VAT Annexure Settings until the patch `rename_vat_annexure_settings_to_connection`.

**VAT Annexure Connection** (`/app/vat-annexure-connection`), editable by System Manager and Super Admin:

| Field | Notes |
|---|---|
| `enabled` | When off, nothing is sent to the app: saving a VAT Annexure Company doesn't sync it |
| `api_url` | Base URL of the app. A trailing `/` is removed. |
| `api_token` | **Password**, created by an admin of the app (its **API tokens** page) |
| `connection_status` | Result of the last **Test Connection** |

**VAT Annexure Company** (`/app/vat-annexure-company`), named after the Company:

| Field | Notes |
|---|---|
| `company` | Link to Company, unique |
| `tin` | 9 digits. Defaults to the Company's Tax ID, and spaces are removed. |
| `rra_password` | **Password**: encrypted in `__Auth` and sent only to the app. Required on create. |
| `enabled` | Unticking it sets the company inactive in the app, which then refuses new annexures and fetches for it |
| `vat_exempted` | **Business VAT Exempted**, off by default. Synced to the app, which then reduces the company's purchase VAT by the factor of its taxable sales (see *Business VAT exempted* below). |
| `synced_tin`, `synced_on` | Read-only. The company is found in the app by `synced_tin`, so changing the TIN updates the same company. |

Permissions:
- **Super Admin** and **Company Admin**: full access. A Company Admin sees only their own company, through the usual Company User Permissions.
- **Super Staff**: read and write, so they can open a company and change its company, TIN, portal, EBM2 user name, password or Enabled. They cannot create or delete one.
- Nobody else can open it, not even to read it.

The doctype is in `SUPER_STAFF_BLOCKED_DOCTYPES`, so the Super Staff sync never copies other roles' permissions onto it; Super Staff's row lives in the doctype JSON instead. The patch `vat_annexure_company_admins_only` removed the Custom DocPerms that an earlier sync had copied.

**RRA VAT Annexure** (`/app/rra-vat-annexure`), named `RRA-ANX-YYYY-#####`. Its route is
deliberately different from the `vat-annexure` Page on the `vat-automation-phase-one` branch.

| Field | Notes |
|---|---|
| `period_type` | **Monthly** (`period_year` + `period_month`), **Quarterly** (`period_year` + `period_quarter`) or **Custom**. The form defaults to last month. |
| `company`, `from_date`, `to_date` | Set once. For Monthly and Quarterly, the dates are filled in from the period, and an unfinished period ends today. For Custom, you pick them. `to_date` can't be in the future, and each company can have only one annexure per period. |
| `auto_created` | Hidden. Set when the daily job created the annexure (see below). |
| `status` | Hidden on the form (the list's indicator shows it): `Draft` (not yet in the app), `Awaiting Reports` or `Generated` |
| `fetch_status`, `fetch_error`, `fetch_started_at`, `fetch_finished_at` | Progress of the last fetch from RRA |
| Totals | Sales rows, total sales (VAT exclusive), taxable sales, sales VAT, purchase rows, purchases without VAT, purchase VAT |
| `issue_count`, `issues` | Rows that RRA's **Validate** button would reject |
| `data_source` | Where the data came from when it was taken from an earlier fetch instead of downloaded (see *Data already fetched*) |
| `annexure_file` | The generated `VatAnnexure.xlsm`, attached as a **private** File and replaced when it is regenerated |
| `remote_id` | The annexure's id in the app |

Permissions: Accounts User can create, fetch and refresh. Accounts Manager can also delete.
Company User Permissions apply as usual through the `company` link.

## Setup

After pulling, run `bench --site <site> migrate` (it creates the doctypes and the Accounting
workspace links), `bench build --app jalipartners` and `bench restart`.

1. **In the VAT Annexure app** (as an admin):
   - Create a user, for example "IAS integration", with the role **Accountant**.
   - On **API tokens**, create a token that acts as that user, and copy it.
   - Or on its server: `php artisan app:create-api-token <email> --name="IAS"`.
2. **In IAS**, open **VAT Annexure Connection**:
   - Tick **Enabled**.
   - Enter the API URL and paste the token.
   - Save, then click **Test Connection**. It should say *Connected as IAS integration (accountant)*. If the token's user is a Viewer, the test fails.
3. For each company, create a **VAT Annexure Company** with its TIN and password. Under **Download Reports From** choose **myRRA** (the default) or **EBM2**; EBM2 also needs the **EBM2 User Name** from the EBM2 login page.
   Saving it adds the company to the app.

## Usage

1. Create a new **RRA VAT Annexure**, then pick the company and the period. Saving it creates the
   annexure in the app.
2. Click **Fetch from RRA**. The page shows that the fetch is running and refreshes every 10
   seconds. This usually takes one to two minutes.
3. When it finishes, the status becomes **Generated**:
   - the totals appear;
   - any validation issues are listed;
   - **Download Annexure** opens the attached `.xlsm`.
4. If it fails, the red banner gives the failed step, for example
   `login: Invalid TIN or password`, and **View Failure Screenshot** shows the myRRA page at
   that moment. Fix the cause, for example the password in VAT Annexure Company, then click
   **Fetch Again from RRA**.

## Data already fetched

When a new annexure is saved, it first tries the data the app already has. A fetch from RRA is
only needed when nothing fits (`use_existing_data`, in `after_insert`):

1. **Same period:** the app already has an annexure for exactly this period, for example the
   daily job's full month. It is generated already, so its totals and workbook are used as they are.
2. **A period that covers it:** the app copies the Sale and Purchase reports of an annexure
   whose period contains this one (API `POST /annexures/{id}/reuse`). For example, the full
   month covers 5–20 of that month, and a quarter covers its months. The workbook keeps only the
   rows dated in this annexure's period. If several qualify, the one with the newest reports is used.
3. **Neither:** the annexure waits for **Fetch from RRA**, as before.

**Data Source** (and a blue banner) says where the data came from and when it was downloaded.
**Fetch Again from RRA** always downloads fresh reports and clears it.

Annexures the daily job made don't block one made by hand for the same period: both then share
the app's annexure, and the job's cleanup never deletes an app annexure that a hand-made one
uses. The daily job itself never reuses data; it always fetches.

## Business VAT exempted

For a business whose sales are mostly VAT exempted, such as a pharmacy, that also sells some taxable
goods. Tick **Business VAT Exempted** on its VAT Annexure Company. The VAT Annexure app then fills
its annexures with:

- `factor = (taxable sales + their VAT) / total sales (VAT exclusive)`, from the same period's
  sales. Exempted and zero-rated sales and exports are not taxable sales; with no taxable sales the
  factor is 0.
- Each purchase: VAT × factor, and amount without VAT = that VAT / 18%, to 4 decimals. Sales are
  unchanged.

The annexure shows the factor (**VAT Exemption Factor**) and **Purchase VAT Before the Factor**
under Totals; **Purchase VAT** is the reduced, claimable amount. Changing the setting affects the
next generation only: **Fetch Again from RRA** rebuilds an existing annexure.

## Daily annexure

`create_daily_annexures` runs every day at 01:00 (system timezone, Africa/Kigali). For every
enabled VAT Annexure Company, it creates the annexure of **the 1st of the month up to
yesterday** (Monthly, `auto_created` ticked) and starts the fetch from RRA.

- When that fetch succeeds, the earlier daily annexures of the same month are deleted, in IAS and
  in the app (`delete_superseded`, called from `refresh_status`). If it fails, yesterday's
  annexure is kept, and the next successful day deletes both.
- On the 1st, yesterday is the last day of the previous month, so that run makes the **full
  previous month**. It is never deleted: the following runs belong to the new month.
- Annexures created by hand are never deleted. If one already exists for exactly the job's period,
  the job skips that company.
- It stops at yesterday because today's sales are not finished at 01:00.
- A company whose RRA password (or EBM2 user name) is wrong gets one failed login attempt per day until it is fixed.

Example for a company: on 8 December, the job makes 1–7 December. Once that succeeds, it deletes
1–6 December. On 1 January it makes 1–31 December and deletes 1–30 December. 1–31 December then
stays.

## Gotchas

- **Failed fetches are never retried automatically.** The app refuses to retry so that repeated
  failed logins can't lock the company's RRA account. Retrying is always a person's decision.
- **Saving a VAT Annexure Company calls the app.** If the app is unreachable or refuses the data
  (for example, a TIN already used by another company there), the save fails with the app's
  message and nothing changes in IAS.
- **Deleting in IAS does not delete in the app.** The app keeps the company and its annexures,
  which still appear on its own pages.
- **The scheduler must be running** for annexures nobody is watching and for the daily job.
  Locally, `pause_scheduler` is on, so neither runs; use **Refresh Status** instead.
- Times from the app are in UTC and stored in the system timezone (Africa/Kigali).

## Troubleshooting

| Symptom | Cause |
|---|---|
| "The VAT Annexure app rejected the API token" | The token was revoked, or mistyped in VAT Annexure Connection |
| "The API token's user is not allowed…" | The token's user in the app is a Viewer |
| "Could not reach the VAT Annexure app" | Wrong URL, the app is down, or a firewall is in the way |
| Stuck on *Queued* | The app's queue worker is not running (see that repo's README, "Fetch from RRA stays on Waiting to start") |
| "No active company has this TIN." | The VAT Annexure Company was never synced, or it is disabled. Open it, change any field (for example re-enter the password) and click **Save**: saving syncs it. Frappe skips saving a document with no changes. |

## Tests

`jalipartners/tests/test_vat_annexure_api.py`, `.../vat_annexure_company/test_vat_annexure_company.py`
and `.../rra_vat_annexure/test_rra_vat_annexure.py` mock HTTP. They need neither the app nor
real companies:

```bash
bench --site test_site run-tests --app jalipartners
```
