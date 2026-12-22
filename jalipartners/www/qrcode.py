"""Login verification QR code page: same as Frappe's, with our own list of authenticator apps (qrcode.html)."""

from frappe.www.qrcode import get_context, get_query_key, get_user_svg_from_cache

no_cache = 1
