// The search bar adds "List" to every list: "VAT Annexure Settings List". Drop it for that page,
// so the search entry reads like its title and menu link.
(() => {
	const utils = frappe.search && frappe.search.utils;
	if (!utils) return;

	const get_doctypes = utils.get_doctypes;
	utils.get_doctypes = function (...args) {
		const results = get_doctypes.apply(this, args);
		results.forEach((result) => {
			if (result.type === "List" && result.match === "VAT Annexure Company") {
				result.label = __("VAT Annexure Settings");
			}
		});
		return results;
	};
})();
