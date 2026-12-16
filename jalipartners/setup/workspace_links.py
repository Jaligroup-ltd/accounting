"""Links to the app's own doctypes in standard ERPNext workspaces.

ERPNext re-syncs its workspaces from JSON on every migrate, so the links are re-added from
after_migrate. Safe to run any number of times.
"""

import json

import frappe

WORKSPACE = "Accounting"
CARD = "Tax Masters"
AFTER_SHORTCUT = "Trial Balance"

# Links added to the CARD of the WORKSPACE, in this order. An existing link to the same doctype
# gets this label. Labels must match the page titles: translations/en.csv shows RRA VAT Annexure
# as "VAT Annexure" (its list as "VAT Annexure List") and VAT Annexure Company as "VAT Annexure
# Settings".
CARD_LINKS = [
	{"label": "VAT Annexure List", "doctype": "RRA VAT Annexure"},
	{"label": "VAT Annexure Settings", "doctype": "VAT Annexure Company"},
	{"label": "VAT Annexure Connection", "doctype": "VAT Annexure Connection"},
]

# Shortcuts at the top of the WORKSPACE, after AFTER_SHORTCUT. An existing shortcut to the same
# doctype gets this label.
SHORTCUTS = [
	{"label": "VAT Annexure List", "doctype": "RRA VAT Annexure"},
]


# Home → "Reports & Masters": the Stock card becomes a VAT & Tax card with these links.
HOME = "Home"
HOME_OLD_CARD = "Stock"
HOME_CARD = "VAT & Tax"
HOME_CARD_LINKS = [
	{"label": "VAT Annexure List", "doctype": "RRA VAT Annexure"},
	{"label": "VAT Annexure Settings", "doctype": "VAT Annexure Company"},
	{"label": "Item Tax Template", "doctype": "Item Tax Template"},
	{"label": "Tax Category", "doctype": "Tax Category"},
]


def add_workspace_links():
	replace_home_stock_card()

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
		_save(ws)


def replace_home_stock_card():
	"""Replace the Stock card of the Home workspace with the VAT & Tax card. Idempotent."""
	if not frappe.db.exists("Workspace", HOME):
		return

	ws = frappe.get_doc("Workspace", HOME)
	rows = list(ws.links)
	card = next(
		(
			i
			for i, row in enumerate(rows)
			if row.type == "Card Break" and row.label in (HOME_OLD_CARD, HOME_CARD)
		),
		None,
	)
	if card is None:
		return
	end = next((i for i in range(card + 1, len(rows)) if rows[i].type == "Card Break"), len(rows))

	wanted = [link for link in HOME_CARD_LINKS if frappe.db.exists("DocType", link["doctype"])]
	current = [(row.label, row.link_to) for row in rows[card + 1 : end]]
	if rows[card].label == HOME_CARD and current == [(link["label"], link["doctype"]) for link in wanted]:
		return

	rows[card].label = HOME_CARD
	rows[card].link_count = len(wanted)
	new = [
		ws.append(
			"links",
			{
				"type": "Link",
				"label": link["label"],
				"link_type": "DocType",
				"link_to": link["doctype"],
				"onboard": 0,
			},
		)
		for link in wanted
	]
	ws.links = rows[: card + 1] + new + rows[end:]
	for i, row in enumerate(ws.links, start=1):
		row.idx = i

	content = json.loads(ws.content or "[]")
	for block in content:
		if block.get("type") == "card" and block["data"].get("card_name") == HOME_OLD_CARD:
			block["data"]["card_name"] = HOME_CARD
	ws.content = json.dumps(content)

	_save(ws)


def _save(ws):
	# Like during migrate: never export the edited standard workspace into ERPNext's files
	in_patch, frappe.flags.in_patch = frappe.flags.in_patch, True
	try:
		ws.save(ignore_permissions=True)
	finally:
		frappe.flags.in_patch = in_patch


def _add_card_link(ws, link):
	existing = next(
		(
			row
			for row in ws.links
			if row.type == "Link" and row.link_type == "DocType" and row.link_to == link["doctype"]
		),
		None,
	)
	if existing:
		if existing.label == link["label"]:
			return False
		existing.label = link["label"]
		return True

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
	content = json.loads(ws.content or "[]")

	existing = next(
		(s for s in ws.shortcuts if s.type == "DocType" and s.link_to == shortcut["doctype"]), None
	)
	if existing and existing.label != shortcut["label"]:
		for block in content:  # the layout refers to shortcuts by label
			if block.get("type") == "shortcut" and block["data"].get("shortcut_name") == existing.label:
				block["data"]["shortcut_name"] = shortcut["label"]
		ws.content = json.dumps(content)
		existing.label = shortcut["label"]
		changed = True

	if not any(
		s.label == shortcut["label"] or (s.type == "DocType" and s.link_to == shortcut["doctype"])
		for s in ws.shortcuts
	):
		ws.append(
			"shortcuts",
			{
				"type": "DocType",
				"link_to": shortcut["doctype"],
				"label": shortcut["label"],
				"doc_view": "List",
			},
		)
		changed = True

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
