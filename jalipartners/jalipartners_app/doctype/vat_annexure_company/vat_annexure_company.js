frappe.ui.form.on("VAT Annexure Company", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("Sync to VAT Annexure App"), () => {
				frappe.call({
					method: "jalipartners.jalipartners_app.doctype.vat_annexure_company.vat_annexure_company.sync_now",
					args: { name: frm.doc.name },
					freeze: true,
					callback() {
						frappe.show_alert({ message: __("Synced"), indicator: "green" });
						frm.reload_doc();
					},
				});
			});
		}
	},

	company(frm) {
		if (!frm.doc.company || frm.doc.tin) return;
		frappe.db.get_value("Company", frm.doc.company, "tax_id").then(({ message }) => {
			if (message && message.tax_id)
				frm.set_value("tin", message.tax_id.replace(/\s+/g, ""));
		});
	},
});
