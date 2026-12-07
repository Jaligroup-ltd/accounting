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
VAT Annexure Settings (API URL + token)
        │
VAT Annexure Company ── on save ──► POST/PATCH /api/v1/companies/{tin}   (TIN + myRRA password)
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
| `jalipartners_app/doctype/vat_annexure_settings/` | Single doctype with the URL, the token (Password field) and the **Test Connection** button |
| `jalipartners_app/doctype/vat_annexure_company/` | One record per Company: the TIN and the myRRA password, synced to the app on save |
| `jalipartners_app/doctype/rra_vat_annexure/` | One record per company and period: buttons, polling, totals, issues and the attached `.xlsm` |
| `hooks.py` → `scheduler_events` | `refresh_in_progress` every 2 minutes, for fetches whose form is closed |
| `setup/workspace_links.py` | `after_migrate`: adds the three doctypes to **Accounting → Tax Masters** and a **VAT Annexure** shortcut. ERPNext resets its workspaces on migrate, so they are re-added every time. |

## The DocTypes

**VAT Annexure Settings** (`/app/vat-annexure-settings`), editable by System Manager and Super Admin:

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
| `synced_tin`, `synced_on` | Read-only. The company is found in the app by `synced_tin`, so changing the TIN updates the same company. |

Permissions: Accounts Manager can edit. Accounts User can read, but the Password field never
shows the password.

**RRA VAT Annexure** (`/app/rra-vat-annexure`), named `RRA-ANX-YYYY-#####`. Its route is
deliberately different from the `vat-annexure` Page on the `vat-automation-phase-one` branch.

| Field | Notes |
|---|---|
| `company`, `from_date`, `to_date` | Set once. The form defaults to last month. `to_date` can't be in the future, and each company can have only one annexure per period. |
| `status` | `Draft` (not yet in the app), `Awaiting Reports` or `Generated` |
| `fetch_status`, `fetch_error`, `fetch_started_at`, `fetch_finished_at` | Progress of the last fetch from RRA |
| Totals | Sales rows, total sales (VAT exclusive), taxable sales, sales VAT, purchase rows, purchases without VAT, purchase VAT |
| `issue_count`, `issues` | Rows that RRA's **Validate** button would reject |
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
2. **In IAS**, open **VAT Annexure Settings**:
   - Tick **Enabled**.
   - Enter the API URL and paste the token.
   - Save, then click **Test Connection**. It should say *Connected as IAS integration (accountant)*. If the token's user is a Viewer, the test fails.
3. For each company, create a **VAT Annexure Company** with its TIN and myRRA password.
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

## Gotchas

- **Failed fetches are never retried automatically.** The app refuses to retry so that repeated
  failed logins can't lock the company's RRA account. Retrying is always a person's decision.
- **Saving a VAT Annexure Company calls the app.** If the app is unreachable or refuses the data
  (for example, a TIN already used by another company there), the save fails with the app's
  message and nothing changes in IAS.
- **Deleting in IAS does not delete in the app.** The app keeps the company and its annexures,
  which still appear on its own pages.
- **The scheduler must be running** for annexures nobody is watching. Locally `pause_scheduler`
  is on, so use **Refresh Status** instead.
- Times from the app are in UTC and stored in the system timezone (Africa/Kigali).

## Troubleshooting

| Symptom | Cause |
|---|---|
| "The VAT Annexure app rejected the API token" | The token was revoked, or mistyped in Settings |
| "The API token's user is not allowed…" | The token's user in the app is a Viewer |
| "Could not reach the VAT Annexure app" | Wrong URL, the app is down, or a firewall is in the way |
| Stuck on *Queued* | The app's queue worker is not running (see that repo's README, "Fetch from RRA stays on Waiting to start") |
| "No active company has this TIN." | The VAT Annexure Company was never synced, or it is disabled. Open it and click **Sync to VAT Annexure App**. |

## Tests

`jalipartners/tests/test_vat_annexure_api.py`, `.../vat_annexure_company/test_vat_annexure_company.py`
and `.../rra_vat_annexure/test_rra_vat_annexure.py` mock HTTP. They need neither the app nor
real companies:

```bash
bench --site test_site run-tests --app jalipartners
```
