"""Links to the app's own desk pages in standard ERPNext workspaces.

ERPNext re-syncs its workspaces from JSON on every migrate, so the links are re-added from
after_migrate. Safe to run any number of times.
"""
import json

import frappe

WORKSPACE = "Accounting"
CARD = "Tax Masters"
AFTER_SHORTCUT = "Trial Balance"

PAGES = [
	{"label": "VAT Annexure", "page": "vat-annexure"},
]


def add_workspace_links():
	if not frappe.db.exists("Workspace", WORKSPACE):
		return

	ws = frappe.get_doc("Workspace", WORKSPACE)
	changed = False
	for p in PAGES:
		if not frappe.db.exists("Page", p["page"]):
			continue
		changed |= _add_card_link(ws, p)
		changed |= _add_shortcut(ws, p)

	if changed:
		# Like during migrate: never export the edited standard workspace into ERPNext's files
		in_patch, frappe.flags.in_patch = frappe.flags.in_patch, True
		try:
			ws.save(ignore_permissions=True)
		finally:
			frappe.flags.in_patch = in_patch


def _add_card_link(ws, p):
	if any(l.type == "Link" and l.link_type == "Page" and l.link_to == p["page"] for l in ws.links):
		return False

	links = list(ws.links)
	card = next((i for i, l in enumerate(links) if l.type == "Card Break" and l.label == CARD), None)
	if card is None:
		return False
	end = next((i for i in range(card + 1, len(links)) if links[i].type == "Card Break"), len(links))

	row = ws.append("links", {
		"type": "Link", "label": p["label"], "link_type": "Page", "link_to": p["page"], "onboard": 0,
	})
	links.insert(end, row)
	ws.links = links
	for i, l in enumerate(ws.links, start=1):
		l.idx = i
	links[card].link_count = (links[card].link_count or 0) + 1
	return True


def _add_shortcut(ws, p):
	if any(s.type == "Page" and s.link_to == p["page"] for s in ws.shortcuts):
		return False

	ws.append("shortcuts", {"type": "Page", "link_to": p["page"], "label": p["label"]})

	content = json.loads(ws.content or "[]")
	if not any(b.get("type") == "shortcut" and b["data"].get("shortcut_name") == p["label"] for b in content):
		block = {"id": frappe.generate_hash(length=10), "type": "shortcut",
				 "data": {"shortcut_name": p["label"], "col": 3}}
		after = next((i for i, b in enumerate(content) if b.get("type") == "shortcut"
					  and b["data"].get("shortcut_name") == AFTER_SHORTCUT), None)
		content.insert(after + 1 if after is not None else len(content), block)
		ws.content = json.dumps(content)
	return True
