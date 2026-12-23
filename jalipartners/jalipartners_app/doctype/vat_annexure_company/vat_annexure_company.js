frappe.ui.form.on("VAT Annexure Company", {
	setup(frm) {
		// Only companies that have no VAT Annexure Settings yet.
		frm.set_query("company", () => ({
			filters: [["name", "not in", frm.__taken_companies || []]],
		}));
	},

	onload(frm) {
		frappe.db
			.get_list("VAT Annexure Company", { fields: ["company"], limit: 0 })
			.then((rows) => {
				frm.__taken_companies = rows
					.map((row) => row.company)
					.filter((company) => company !== frm.doc.company);
			});
	},

	company(frm) {
		if (!frm.doc.company) return;
		frappe.db.get_value("Company", frm.doc.company, "tax_id").then(({ message }) => {
			if (message && message.tax_id)
				frm.set_value("tin", message.tax_id.replace(/\s+/g, ""));
		});
	},
});
