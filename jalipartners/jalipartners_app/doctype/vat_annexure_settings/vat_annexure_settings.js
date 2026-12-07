frappe.ui.form.on("VAT Annexure Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Test Connection"), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save the settings first."));
				return;
			}
			frappe.call({
				method: "jalipartners.jalipartners_app.doctype.vat_annexure_settings.vat_annexure_settings.test_connection",
				freeze: true,
				freeze_message: __("Connecting to the VAT Annexure app..."),
				callback(r) {
					frappe.show_alert({ message: r.message, indicator: "green" });
				},
				always() {
					frm.reload_doc();
				},
			});
		});
	},
});
