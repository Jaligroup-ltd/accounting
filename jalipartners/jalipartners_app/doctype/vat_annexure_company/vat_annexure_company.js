frappe.ui.form.on("VAT Annexure Company", {
	company(frm) {
		if (!frm.doc.company || frm.doc.tin) return;
		frappe.db.get_value("Company", frm.doc.company, "tax_id").then(({ message }) => {
			if (message && message.tax_id)
				frm.set_value("tin", message.tax_id.replace(/\s+/g, ""));
		});
	},
});
