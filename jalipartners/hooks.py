app_name = "jalipartners"
app_title = "Jalipartners App"
app_publisher = "Jali Group"
app_description = "accounting firm"
app_email = "desire.mukunzi@jaligroup.rw"
app_license = "mit"
app_include_js = [
	"/assets/jalipartners/js/company_restriction.js",
	"/assets/jalipartners/js/vat_annexure_search.js",
]
override_whitelisted_methods = {
	"erpnext.setup.utils.get_exchange_rate": "jalipartners.currency.get_exchange_rate"
}
# Tests run with `bench run-tests --app jalipartners`, which only runs this app's before_tests.
# ERPNext's sets up an empty test site (company, warehouse types, fiscal year), which the
# test records of doctypes linked to Company need.
before_tests = "erpnext.setup.utils.before_tests"

doc_events = {
	"*": {
		"validate": "jalipartners.utils.set_user_company",
		"before_insert": "jalipartners.utils.set_user_company",
		"on_trash": "jalipartners.utils.block_super_staff_delete",
		"before_cancel": "jalipartners.utils.block_super_staff_cancel",
	},
	"Company": {
		"validate": "jalipartners.jalipartners_app.doctype.vat_annexure_company.vat_annexure_company.validate_unique_company_tin"
	},
	"Sales Invoice": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Purchase Invoice": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Payment Entry": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Journal Entry": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Delivery Note": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Sales Order": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Purchase Order": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
	"Stock Entry": {"before_submit": "jalipartners.utils.prevent_submit_for_basic"},
}

# Custom Login and splash logo (fallback values — used only when DB fields are empty)
app_logo_url = "/assets/jalipartners/images/jali_partners_transparent.png"

# Optional: also override the login page splash
splash_image = "/assets/jalipartners/images/jali_partners_transparent.png"

# Optional: browser tab favicon
website_context = {
	"favicon": "/assets/jalipartners/images/jali_partners_transparent.png",
	"splash_image": "/assets/jalipartners/images/jali_partners_transparent.png",
	"footer_powered": '<a href="https://jalipartners.com">Powered by Jalipartners</a>',
	"hide_footer_signup": True,
}

# Re-assert branding on every `bench migrate` to prevent ERPNext defaults
# from winning the hook-fallback race when DB fields are empty.
before_migrate = "jalipartners.branding.apply_branding"
dashboard_chart_source = "jalipartners.jalipartners.api.dashboard"
after_migrate = [
	"jalipartners.setup.user_customization.setup_user_role_profile_restrictions",
	"jalipartners.branding.rename_pos_workspace",
	"jalipartners.setup.workspace_links.add_workspace_links",
]
doctype_js = {
	"Bank Reconciliation Tool": "public/js/cash_coding.js",
	"Sales Invoice": "public/js/sales_invoice.js",
}
doctype_list_js = {
	"Item": "public/js/item_list.js",
}

# RRA VAT Annexure (VAT Annexure app): follow fetches whose form nobody has open, and at 01:00
# create each company's annexure of the month up to yesterday.
scheduler_events = {
	"cron": {
		"*/2 * * * *": [
			"jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure.refresh_in_progress",
		],
		"0 1 * * *": [
			"jalipartners.jalipartners_app.doctype.rra_vat_annexure.rra_vat_annexure.create_daily_annexures",
		],
	},
}
