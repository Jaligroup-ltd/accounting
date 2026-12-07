"""Links to the app's own doctypes in standard ERPNext workspaces.

ERPNext re-syncs its workspaces from JSON on every migrate, so the links are re-added from
after_migrate. Safe to run any number of times.
"""

import json

import frappe

WORKSPACE = "Accounting"
CARD = "Tax Masters"
AFTER_SHORTCUT = "Trial Balance"

# Links added to the CARD of the WORKSPACE, in this order.
CARD_LINKS = [
	{"label": "VAT Annexure", "doctype": "RRA VAT Annexure"},
	{"label": "VAT Annexure Company", "doctype": "VAT Annexure Company"},
	{"label": "VAT Annexure Settings", "doctype": "VAT Annexure Settings"},
]

# Shortcuts at the top of the WORKSPACE, after AFTER_SHORTCUT.
SHORTCUTS = [
	{"label": "VAT Annexure", "doctype": "RRA VAT Annexure"},
]


def add_workspace_links():
	if not frappe.db.exists("Workspace", WORKSPACE):
		return

	ws = frappe.get_doc("Workspace", WORKSPACE)
	changed = False
	for link in CARD_LINKS:
		if frappe.db.exists("DocType", link["doctype"]):
			changed |= _add_card_link(ws, link)
	for shortcut in SHORTCUTS:
		if frappe.db.exists("DocType", shortcut["doctype"]):
			changed |= _add_shortcut(ws, shortcut)

	if changed:
		# Like during migrate: never export the edited standard workspace into ERPNext's files
		in_patch, frappe.flags.in_patch = frappe.flags.in_patch, True
		try:
			ws.save(ignore_permissions=True)
		finally:
			frappe.flags.in_patch = in_patch


def _add_card_link(ws, link):
	if any(
		row.type == "Link" and row.link_type == "DocType" and row.link_to == link["doctype"] for row in ws.links
	):
		return False

	rows = list(ws.links)
	card = next((i for i, row in enumerate(rows) if row.type == "Card Break" and row.label == CARD), None)
	if card is None:
		return False
	end = next((i for i in range(card + 1, len(rows)) if rows[i].type == "Card Break"), len(rows))

	new = ws.append(
		"links",
		{
			"type": "Link",
			"label": link["label"],
			"link_type": "DocType",
			"link_to": link["doctype"],
			"onboard": 0,
		},
	)
	rows.insert(end, new)
	ws.links = rows
	for i, row in enumerate(ws.links, start=1):
		row.idx = i
	rows[card].link_count = (rows[card].link_count or 0) + 1
	return True


def _add_shortcut(ws, shortcut):
	changed = False
	if not any(
		s.label == shortcut["label"] or (s.type == "DocType" and s.link_to == shortcut["doctype"])
		for s in ws.shortcuts
	):
		ws.append(
			"shortcuts",
			{"type": "DocType", "link_to": shortcut["doctype"], "label": shortcut["label"], "doc_view": "List"},
		)
		changed = True

	content = json.loads(ws.content or "[]")
	if not any(
		block.get("type") == "shortcut" and block["data"].get("shortcut_name") == shortcut["label"]
		for block in content
	):
		block = {
			"id": frappe.generate_hash(length=10),
			"type": "shortcut",
			"data": {"shortcut_name": shortcut["label"], "col": 3},
		}
		after = next(
			(
				i
				for i, b in enumerate(content)
				if b.get("type") == "shortcut" and b["data"].get("shortcut_name") == AFTER_SHORTCUT
			),
			None,
		)
		content.insert(after + 1 if after is not None else len(content), block)
		ws.content = json.dumps(content)
		changed = True
	return changed
