frappe.listview_settings["RRA VAT Annexure"] = {
	add_fields: ["status", "fetch_status", "issue_count"],
	onload(listview) {
		listview.page_title = __("VAT Annexure List");
		listview.set_title();
	},
	get_indicator(doc) {
		if (["Queued", "Running"].includes(doc.fetch_status))
			return [__("Fetching"), "blue", "fetch_status,in,Queued,Running"];
		if (doc.fetch_status === "Failed")
			return [__("Fetch Failed"), "red", "fetch_status,=,Failed"];
		if (doc.status === "Generated" && doc.issue_count)
			return [__("Has Issues"), "orange", "issue_count,>,0"];
		if (doc.status === "Generated") return [__("Generated"), "green", "status,=,Generated"];
		return [__(doc.status), "gray", `status,=,${doc.status}`];
	},
};
