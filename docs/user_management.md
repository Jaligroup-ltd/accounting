# User Management Module: Developer Guide


This guide explains how access control works in the platform, where the code lives, how roles are provisioned, and how to change or debug it safely.

---

## 1. Overview

Access is controlled in five layers. A user needs to pass all the layers that apply to what they are trying to do.

| Layer | Mechanism | Where it is defined |
|---|---|---|
| 1. DocType permissions | Custom DocPerm rows per role | Provisioned by `setup/user_customization.py` (Super Staff) and standard ERPNext roles (everyone else) |
| 2. Company scoping | User Permission records on `Company` | Created per user when a company user is set up |
| 3. Report and Page access | Role lists on each Report and Page, plus Custom Role records | Standard role lists from ERPNext, extended for Super Staff by `sync_super_staff_report_page_access()` |
| 4. Workspace visibility | Home and module workspaces hide every item the user cannot open | Derived from layers 1 and 3, nothing is configured separately |
| 5. Server-side hooks | `doc_events` handlers that reject specific actions | `jalipartners/utils.py`, registered in `hooks.py` |

Layers 1 to 4 are declarative. Layer 5 exists because Frappe permissions are **additive** (the most permissive role a user holds wins), so some rules cannot be expressed as role permissions at all.

## 2. Role model

Every user is created with exactly one Role Profile. The Role Profile field on the User form is mandatory and its dropdown is restricted to the approved list (see section 5).

| Role Profile | Scope | Summary |
|---|---|---|
| Super Admin | All companies | Cross-company oversight, full operational and user administration |
| Company Admin | One company | Full operational control in their company, can manage Company Staff and Company Basic users for it |
| Company Staff | One company | Submits transactions. No cancel, amend or delete |
| Company Basic | One company | Drafts only. Cannot submit |
| Super Staff | All companies | Company Staff capabilities in every company. No cancel, amend, delete or user administration |
| Credentials Feeder | n/a | Service-style profile used for bank credential feeding. Treated as a higher role by the Company Basic submit rule |

The list of approved profiles is the constant `ALLOWED_ROLE_PROFILES` in `setup/user_customization.py`. Adding a profile there is what makes it selectable on the User form.

### 2.1 How company scoping works

Frappe only filters by company when a User Permission on `Company` exists for the user. The platform relies on that:

- **Company Admin, Company Staff, Company Basic:** each has a Company User Permission for their own company, so every list, report and link field is filtered to it.
- **Super Admin and Super Staff:** have no Company User Permission, so nothing is filtered and they see every company.

`get_user_permitted_company()` in `utils.py` encodes the same rule for code that needs to know the user's company:

| User | Result |
|---|---|
| Administrator | `None` (unrestricted) |
| Has Super Admin or Super Staff role | `None` (unrestricted) |
| Has a Company User Permission | That company |
| Otherwise | The user's default company |

`set_user_company` uses it to auto-fill the `company` field on documents. Because Super Admin and Super Staff get `None`, they are never auto-assigned a company and must choose one on each document.

## 3. Code map

| File | Responsibility |
|---|---|
| `jalipartners/utils.py` | `get_user_permitted_company`, `set_user_company`, `prevent_submit_for_basic`, `block_super_staff_delete`, `block_super_staff_cancel` |
| `jalipartners/setup/user_customization.py` | Role Profile restrictions on the User form, Super Staff role, permissions, role profile, report and page access |
| `jalipartners/hooks.py` | Registers the doc event handlers and the `after_migrate` entry point |

Everything in `user_customization.py` is called from one function, `setup_user_role_profile_restrictions()`, which is registered as an `after_migrate` hook. It is idempotent, so it runs on every `bench migrate`.

## 4. Server-side hooks

All handlers live in `utils.py` and apply to every doctype and every way of saving a document (desk, API, scripts).

| Handler | Event | Rule |
|---|---|---|
| `set_user_company` | validate, before insert | Fills `company` from the user's permitted company when empty. Skipped for Administrator and for users where `get_user_permitted_company()` returns `None` |
| `prevent_submit_for_basic` | submit | Blocks Company Basic users from submitting unless they also hold Company Staff, Company Admin, Super Admin or Credentials Feeder |
| `block_super_staff_delete` | `on_trash` | Rejects deletion by Super Staff unless the user also holds System Manager, Super Admin or Company Admin. Housekeeping doctypes are exempt |
| `block_super_staff_cancel` | `before_cancel` | Same rule for cancellation. Amending needs a cancel first, so this blocks amend too |

Registration in `hooks.py` (merge into your existing `doc_events["*"]`, do not replace it):

```python
doc_events = {
	"*": {
		# ...existing handlers (set_user_company, prevent_submit_for_basic)...
		"on_trash": "jalipartners.utils.block_super_staff_delete",
		"before_cancel": "jalipartners.utils.block_super_staff_cancel",
	},
}
```

The delete hook exempts records that normal use removes as a side effect, otherwise everyday actions fail with "Super Staff users cannot delete records":

```python
SUPER_STAFF_DELETE_EXEMPT = {
	"ToDo", "Comment", "Notification Log", "Route History",
	"Access Log", "Energy Point Log", "Prepared Report",
}
```

If a Super Staff user hits that error on something that is not business data, add the doctype to this set.

**Important:** a hook that points at a function that does not exist breaks that event for **every** user, including Administrator (see troubleshooting, section 9). Always deploy `hooks.py` and `utils.py` together.

## 5. Provisioning (`setup/user_customization.py`)

`setup_user_role_profile_restrictions()` runs these steps in order:

1. `setup_super_staff()`: creates the role, syncs DocType permissions, then calls `sync_super_staff_report_page_access()` and clears the cache.
2. `setup_super_staff_role_profile()`: creates the Super Staff Role Profile containing only the Super Staff role.
3. Property Setter on `User.role_profile_name`: makes the field mandatory.
4. Property Setter on `User.role_profile_name`: adds a link filter so the dropdown only offers `ALLOWED_ROLE_PROFILES`.

Property Setters are created or updated through `_set_property()`, which is idempotent.

### 5.1 Constants you may need to edit

| Constant | Purpose |
|---|---|
| `ALLOWED_ROLE_PROFILES` | Role Profiles selectable on the User form |
| `SUPER_STAFF_SOURCE_ROLE` | Role Profile whose roles Super Staff is cloned from (`Company Staff`) |
| `SUPER_STAFF_PERMS` | The permission types that are copied |
| `SUPER_STAFF_DENIED_PERMS` | Always forced to 0: `delete`, `cancel`, `amend` |
| `SUPER_STAFF_BLOCKED_DOCTYPES` | Admin-type doctypes Super Staff never gets (User, Role, User Permission, Custom Role, DocPerm, Custom DocPerm, Has Role, Role Profile, Module Profile, Server Script, Custom Field, Property Setter, Customize Form, System Settings, Bank Credential, Deleted Document) |
| `SUPER_STAFF_SETTINGS_READ_ONLY` | Settings doctypes that are read-only for Super Staff (Accounts, Selling, Buying, Stock Settings, Global Defaults) |
| `SUPER_STAFF_EXTRA_PERMS` | Doctypes the source roles do not cover but Super Staff needs (currently Bank Reconciliation Tool and Bank Statement Import) |
| `SUPER_STAFF_NEVER_INHERIT` | Roles never used as a permission source (System Manager, Administrator, All, Guest) |

## 6. How Super Staff is built

Super Staff is generated, not hand-maintained. On every migration:

1. **Source roles** are the Company Staff role plus every role in the Company Staff Role Profile, minus `SUPER_STAFF_NEVER_INHERIT`.
2. **Permissions are merged** per doctype (permission level 0). Custom DocPerm rows win over standard DocPerm rows, matching how Frappe resolves them. A permission is on if any source role grants it. `if_owner` survives only if every contributing row has it.
3. **Extras are added** from `SUPER_STAFF_EXTRA_PERMS`.
4. **Restrictions are applied:** blocked doctypes are skipped, `delete`, `cancel` and `amend` are forced off, and settings doctypes keep `read` only.
5. **Rows are written directly** to Custom DocPerm. Nothing is rewritten if the row already matches, so later migrations report `0 changed`.
6. **Reports and Pages** get Super Staff added to their role lists (next section).

The practical consequence: **changing what Company Staff can do automatically changes what Super Staff can do** at the next migrate, with delete, cancel and amend always removed.

### 6.1 Reports and Pages

Reports and Pages are not governed by DocPerms. Each has its own role list, and the user also needs `report` permission on the report's reference doctype. Missing access shows up as "You don't have access to Report: X".

`sync_super_staff_report_page_access()` finds every Report and Page whose role list includes a source role (directly or through an existing Custom Role) and gives Super Staff access.

It uses **Custom Role** records because ERPNext resets the standard role lists of standard reports and pages from their JSON on every migrate. A Custom Role survives that.

Rules the function must follow:

- **A Custom Role can act as the complete role list for a report or page**, depending on the Frappe version (it either extends or replaces the standard list). A Custom Role the function creates must therefore contain the standard roles **plus** Super Staff. A Custom Role containing only Super Staff locks every other role out.
- Custom Roles created by someone else keep their own list and only gain Super Staff.
- If a Custom Role containing only Super Staff is found (left by an earlier version of the function), the function repairs it by adding the standard roles back.

### 6.2 Workspace visibility

The Home workspace and module workspaces hide every chart, link and shortcut the user cannot open. Nothing is configured per role. If Super Staff sees less than Super Admin on Home, the cause is a missing DocType permission or a missing report or page role, never a workspace setting. Use the diagnostic in section 8.3 to list exactly what is hidden.

Some items are deliberately hidden from Super Staff. The most important is **Permission Manager**, which is the tool for editing role permissions. Import Data, Opening Invoice Creation Tool and Chart of Accounts Importer are also not granted, because they are bulk-write or ledger-changing tools. To allow one, add it to `SUPER_STAFF_EXTRA_PERMS`.

## 7. Common changes

### 7.1 Let Super Staff use another doctype the source roles do not cover

Add it to `SUPER_STAFF_EXTRA_PERMS`:

```python
SUPER_STAFF_EXTRA_PERMS = {
	"Bank Reconciliation Tool": {"read": 1, "write": 1},
	"Bank Statement Import": {"read": 1, "write": 1, "create": 1},
	"Your Doctype": {"read": 1, "write": 1, "create": 1},
}
```

Delete, cancel and amend stay off regardless. Run `bench migrate`.

### 7.2 Stop Super Staff touching a doctype

Add it to `SUPER_STAFF_BLOCKED_DOCTYPES`. Existing rows for it are not removed automatically, so also delete the Super Staff Custom DocPerm row for that doctype (Role Permissions Manager, or the console).

### 7.3 Make a setting readable but not editable

Add the doctype to `SUPER_STAFF_SETTINGS_READ_ONLY`.

### 7.4 Add a new role profile

1. Create the Role Profile in ERPNext (or in setup code, following `setup_super_staff_role_profile()`).
2. Add its name to `ALLOWED_ROLE_PROFILES`.
3. If it needs code-level rules, add a handler in `utils.py` and register it in `hooks.py`.
4. Run `bench migrate`. The dropdown filter updates automatically.

### 7.5 Change what Super Staff is cloned from

Change `SUPER_STAFF_SOURCE_ROLE`. Be aware that cloning from a higher tier (for example Company Admin) widens Super Staff beyond staff-level work.

## 8. Deployment and verification

### 8.1 Deploy

```bash
git pull
bench --site site_name migrate
bench restart
bench --site site_name clear-cache   # if the UI looks stale
```

Restart matters: running workers keep the old Python modules in memory, which causes "module has no attribute" errors after a deploy.

Expected migrate output from this module:

```
Super Staff permissions synced (N of M doctypes changed)
Super Staff Report access: N updated
Super Staff Page access: N updated
✓ User Role Profile restrictions applied
```

The first run changes many rows. Later runs should report `0` for all of them.

### 8.2 Verify permissions for a test user

Use a test user with the Super Staff Role Profile and **no** Company User Permission. In `bench --site site_name console`:

```python
from frappe.permissions import has_permission

u = "<super staff test user email>"

for dt in ("Sales Invoice", "Payment Entry", "Journal Entry"):
	print(dt, {p: has_permission(dt, p, user=u)
		for p in ("read", "write", "create", "submit", "cancel", "amend", "delete")})

print("Accounts Settings write:", has_permission("Accounts Settings", "write", user=u))  # False
print("User read:", has_permission("User", "read", user=u))                              # False

frappe.set_user(u)
print("Balance Sheet:", frappe.get_doc("Report", "Balance Sheet").is_permitted())          # True
frappe.set_user("Administrator")
```

Expected for Super Staff on transactional doctypes: read, write, create, submit true; cancel, amend, delete false.

### 8.3 List what is hidden on Home for a user

```python
ws = frappe.get_doc("Workspace", "Home")

def hidden(user):
	frappe.set_user(user)
	out = []
	for c in ws.charts:
		if not frappe.has_permission("Dashboard Chart", doc=c.chart_name):
			out.append(("chart", c.chart_name))
	for l in ws.links:
		if l.type != "Link":
			continue
		if l.link_type in ("Report", "Page"):
			ok = frappe.get_doc(l.link_type, l.link_to).is_permitted()
		elif l.link_type == "DocType":
			ok = frappe.has_permission(l.link_to)
		else:
			continue
		if not ok:
			out.append((l.link_type, l.link_to))
	frappe.set_user("Administrator")
	return out

print(hidden("<user email>"))
```

### 8.4 Manual test checklist after any change to this module

| Check | As | Expected |
|---|---|---|
| Create, edit and submit a Sales Invoice in two different companies | Super Staff | Works in both |
| Cancel a submitted invoice | Super Staff | Rejected ("cannot cancel submitted documents") |
| Delete a draft document | Super Staff | Rejected ("cannot delete records") |
| Open `/app/user` | Super Staff | No access |
| Open Balance Sheet, P&L, Trial Balance, General Ledger | Super Staff | Opens |
| Home page | Super Admin, Company Admin, Company Staff | Charts and report links load, no "You don't have access" |
| Submit a document | Company Basic | Rejected |
| Delete and cancel | Super Admin, Company Admin | Still works |
| Create a user | Super Admin | Role Profile is mandatory and limited to the approved list |

## 9. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `AttributeError: module 'jalipartners.utils' has no attribute 'block_super_staff_delete'` on any delete or cancel, for every user including Administrator | `hooks.py` references a handler that is not in the loaded `utils.py` (not deployed, workers not restarted, or a `utils/` package shadows `utils.py`) | Confirm with `import jalipartners.utils as u; print(u.__file__, [n for n in dir(u) if "super_staff" in n])`, deploy both files together, `bench restart` |
| `bench migrate` stops after `Executing after_migrate hooks...` | An earlier version of the permission sync validated every permission property individually, thousands of validations | Use the direct-write version of `_upsert_super_staff_perm`. Progress lines appear every 50 doctypes |
| "No permission for Accounts Settings" while creating an invoice | Settings doctypes are read by many forms. The permission clone missed them | Ensure Super Staff has `read` on `SUPER_STAFF_SETTINGS_READ_ONLY` doctypes (cloning from every role in the Company Staff Role Profile covers this) |
| "You don't have access to Report: X" for Super Staff | Super Staff is not in the report's role list | Run `bench migrate` so `sync_super_staff_report_page_access()` runs |
| "You don't have access to Report: X" for **other** roles, charts stuck on "Loading..." on Home | A Custom Role for that report contains only Super Staff and replaced the standard list | Run the repair below, then deploy the corrected sync function before the next migrate |
| Super Staff sees fewer links or charts on Home than Super Admin | Items are hidden when the user lacks the DocType permission or report role | Run the diagnostic in 8.3 and fix the specific gaps |
| `Failed to decrypt key Email Account.Jalipartners.password` when saving a new user | "Send Welcome Email" tries to send through the default outgoing Email Account, whose password was encrypted with a different `encryption_key` than the one in `site_config.json` (site restored or copied without its config) | Untick Send Welcome Email as a workaround. Real fix: restore the original `encryption_key` in `site_config.json`, or re-enter the Email Account password (and any other affected secrets) |

### 9.1 Repair: Custom Roles that contain only Super Staff

```python
removed = []
for name in frappe.get_all("Custom Role", pluck="name"):
	roles = frappe.get_all("Has Role", filters={"parent": name, "parenttype": "Custom Role"}, pluck="role")
	if set(roles) == {"Super Staff"}:
		frappe.delete_doc("Custom Role", name, ignore_permissions=True)
		removed.append(name)
frappe.db.commit()
frappe.clear_cache()
print(len(removed), removed[:10])
```

This only removes Custom Roles whose sole role is Super Staff, which are always created by the sync function. Custom Roles created manually through the Role Permission tool are untouched.

### 9.2 Find broken encrypted values

If the encryption key may have changed, list every stored secret that can no longer be decrypted (identifiers only, never values):

```python
from frappe.utils.password import get_decrypted_password

bad = []
for r in frappe.db.sql(
	"select doctype, name, fieldname from `__Auth` where encrypted = 1", as_dict=True
):
	try:
		get_decrypted_password(r.doctype, r.name, r.fieldname)
	except Exception:
		bad.append((r.doctype, r.name, r.fieldname))
print(bad)
```

Back up `site_config.json` before touching `encryption_key`. Changing it while other values still decrypt breaks all of them.

## 10. Design rules and gotchas

These came out of real failures. Follow them when extending the module.

1. **Permissions are additive.** The most permissive role a user holds wins. Never combine Super Staff with System Manager, Company Admin or Super Admin, and keep the Super Staff Role Profile to the Super Staff role only. Rules that must hold regardless of roles belong in a server-side hook.
2. **System Manager bypasses User Permissions entirely**, so it also bypasses company scoping. Never give it to company-scoped users.
3. **Custom DocPerm shadows standard DocPerm per doctype.** As soon as a doctype has any Custom DocPerm row, Frappe ignores its standard rows. Always call `setup_custom_perms(doctype)` first, which copies the standard rows across, before adding a row.
4. **Do not use `add_permission` and `update_permission_property` in bulk.** They validate on every call and made `bench migrate` appear to hang. Write Custom DocPerm rows directly and skip rows that already match.
5. **Standard report and page role lists are reset on migrate.** Do not edit them in place. Use Custom Role, and keep the standard roles in it.
6. **A Custom Role is a full role list, not an addition.** Never create one that contains only the role you want to add.
7. **Reports need two things:** the role on the report or page, and `report` permission on the report's reference doctype.
8. **Deploy `hooks.py` and the module it references together, then restart.** A hook pointing at a missing function breaks that event for all users.
9. **Hooks must run for system actions too.** `block_super_staff_delete` runs inside normal flows, so keep the exempt set accurate and test everyday actions (comments, assignments, notifications) as Super Staff.
10. **Keep everything idempotent.** The setup runs on every migrate, so it must change nothing when nothing needs changing and print `0` for unchanged work.

## 11. Open items

| Item | Status |
|---|---|
| `create_company_user` whitelisted method | Status unconfirmed. It may have been lost when the `api/` folder was removed. If it still exists, it must check explicitly for Company Admin or Super Admin so Super Staff can never call it |
| "Company: Xero Demo" selector on the Home page | Appears for Super Staff, source not yet identified. Likely a Home workspace customization that uses the user's default company. Needs the customization code to confirm |
| Remaining Home items hidden from Super Staff | Re-run the diagnostic in 8.3 after the next migrate and decide per item whether it belongs in `SUPER_STAFF_EXTRA_PERMS` |
| Encryption key mismatch on Email Account `Jalipartners` | Needs the original key restored or secrets re-entered (section 9) |
