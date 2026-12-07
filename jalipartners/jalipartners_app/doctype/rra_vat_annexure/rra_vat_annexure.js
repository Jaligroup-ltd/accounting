// Fetching from RRA runs in the VAT Annexure app's queue (a minute or two); while it runs the
// form polls refresh_status every POLL_SECONDS and stops when the fetch has finished.
const POLL_SECONDS = 10;

frappe.ui.form.on("RRA VAT Annexure", {
	onload(frm) {
		if (frm.is_new() && !frm.doc.from_date) {
			// Default to last month.
			const first_of_this_month = frappe.datetime.month_start();
			frm.set_value("from_date", frappe.datetime.add_months(first_of_this_month, -1));
			frm.set_value("to_date", frappe.datetime.add_days(first_of_this_month, -1));
		}
	},

	refresh(frm) {
		stop_polling(frm);
		if (frm.is_new()) return;

		set_indicator(frm);

		if (frm.doc.remote_id) {
			const label = frm.doc.fetch_status ? __("Fetch Again from RRA") : __("Fetch from RRA");
			if (!in_progress(frm)) {
				frm.add_custom_button(label, () => fetch_from_rra(frm)).addClass("btn-primary");
			}
			frm.add_custom_button(__("Refresh Status"), () => refresh_status(frm));
		}

		if (frm.doc.annexure_file) {
			frm.add_custom_button(__("Download Annexure"), () =>
				window.open(frm.doc.annexure_file)
			);
		}

		if (frm.doc.fetch_status === "Failed" && frm.doc.fetch_screenshot_url) {
			frm.add_custom_button(__("View Failure Screenshot"), () => show_screenshot(frm));
		}

		if (in_progress(frm)) start_polling(frm);
	},
});

function in_progress(frm) {
	return ["Queued", "Running"].includes(frm.doc.fetch_status);
}

function set_indicator(frm) {
	if (in_progress(frm)) {
		frm.dashboard.set_headline_alert(
			__(
				"Fetching the reports from myRRA. This usually takes a minute or two; this page updates by itself."
			),
			"blue"
		);
	} else if (frm.doc.fetch_status === "Failed") {
		frm.dashboard.set_headline_alert(
			__("Fetch from RRA failed: {0}", [
				frappe.utils.escape_html(frm.doc.fetch_error || ""),
			]),
			"red"
		);
	} else if (frm.doc.status === "Generated" && frm.doc.issue_count) {
		frm.dashboard.set_headline_alert(
			__("{0} rows would be rejected by RRA's Validate button. See Validation Issues.", [
				frm.doc.issue_count,
			]),
			"orange"
		);
	} else {
		frm.dashboard.clear_headline();
	}
}

function fetch_from_rra(frm) {
	const go = () =>
		frm.call({
			doc: frm.doc,
			method: "fetch_from_rra",
			freeze: true,
			freeze_message: __("Starting the fetch from myRRA..."),
			callback: () => frm.refresh(),
		});

	if (frm.doc.status === "Generated") {
		frappe.confirm(__("Fetch the reports again from myRRA and regenerate the annexure?"), go);
	} else {
		go();
	}
}

function refresh_status(frm, quiet) {
	return frm.call({
		doc: frm.doc,
		method: "refresh_status",
		freeze: !quiet,
		callback: () => frm.refresh(),
	});
}

function start_polling(frm) {
	frm._vat_poll = setTimeout(() => {
		if (frm.doc && !frm.is_dirty()) refresh_status(frm, true);
	}, POLL_SECONDS * 1000);
}

function stop_polling(frm) {
	clearTimeout(frm._vat_poll);
}

function show_screenshot(frm) {
	frm.call({ doc: frm.doc, method: "get_fetch_screenshot", freeze: true }).then(
		({ message }) => {
			const dialog = new frappe.ui.Dialog({
				title: __("myRRA page when the fetch failed"),
				size: "extra-large",
			});
			dialog.$body.append(
				$("<img>", {
					src: message,
					alt: __("Failure screenshot"),
					style: "max-width: 100%; border: 1px solid var(--border-color);",
				})
			);
			dialog.show();
		}
	);
}
