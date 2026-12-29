// Fetching from RRA runs in the VAT Annexure app's queue (a minute or two); while it runs the
// form polls refresh_status every POLL_SECONDS and stops when the fetch has finished.
const POLL_SECONDS = 10;

frappe.ui.form.on("RRA VAT Annexure", {
	onload(frm) {
		if (frm.is_new() && !frm.doc.period_year) {
			// Default to last month.
			const last_month = frappe.datetime.str_to_obj(
				frappe.datetime.add_months(frappe.datetime.month_start(), -1)
			);
			frm.set_value({
				period_year: last_month.getFullYear(),
				period_month: months(frm)[last_month.getMonth()],
			});
		}
	},

	period_type: set_period_dates,
	period_year: set_period_dates,
	period_month: set_period_dates,
	period_quarter: set_period_dates,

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

function months(frm) {
	return frm.fields_dict.period_month.df.options.split("\n");
}

// Mirrors set_period_dates() on the server, which has the last word when saving.
function set_period_dates(frm) {
	const { period_type, period_year } = frm.doc;
	if (!frm.is_new()) return;
	if (period_type === "Custom" || !period_year) {
		set_to_date_note(frm, "");
		return;
	}

	let first_month, count;
	if (period_type === "Monthly") {
		first_month = months(frm).indexOf(frm.doc.period_month);
		count = 1;
	} else {
		first_month = (parseInt((frm.doc.period_quarter || "").charAt(1)) - 1) * 3;
		count = 3;
	}
	if (!(first_month >= 0)) return;

	const from_date = frappe.datetime.obj_to_str(new Date(period_year, first_month, 1));
	const last_day = frappe.datetime.obj_to_str(new Date(period_year, first_month + count, 0));
	const today = frappe.datetime.get_today();
	const unfinished = last_day > today;
	frm.set_value({ from_date, to_date: unfinished ? today : last_day });
	set_to_date_note(
		frm,
		unfinished
			? __("This period is not finished yet, so it ends today ({0}).", [
					frappe.datetime.str_to_user(today),
			  ])
			: ""
	);
}

function set_to_date_note(frm, note) {
	frm.set_df_property("to_date", "description", note);
}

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
	} else if (frm.doc.data_source) {
		// Data taken from an earlier fetch instead of downloaded for this annexure.
		frm.dashboard.set_headline_alert(frappe.utils.escape_html(frm.doc.data_source), "blue");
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
