// VAT Annexure: preview one sheet of RRA's VAT annexure workbook and export the workbook.
// Server side: jalipartners/vat_annexure/ (one module per sheet). This page is generic:
// sheets, columns and totals all come from the server, so a new sheet needs no change here.

frappe.pages["vat-annexure"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("VAT Annexure"),
		single_column: true,
	});
	wrapper.vat_annexure = new VatAnnexurePage(page);
};

const VAT_ANNEXURE_API = "jalipartners.vat_annexure";

class VatAnnexurePage {
	constructor(page) {
		this.page = page;
		this.data = null;
		this.make_filters();
		this.$body = $('<div class="vat-annexure-body"></div>').appendTo(page.main);
		this.add_styles();
		this.show_message(__("Pick a sheet, a company and a period, then click View."));
	}

	make_filters() {
		// VAT returns are monthly: default to last month
		const last_month = frappe.datetime.add_months(frappe.datetime.get_today(), -1);

		this.sheet = this.page.add_field({
			fieldname: "sheet",
			label: __("Sheet"),
			fieldtype: "Select",
			reqd: 1,
			change: () => this.clear(),
		});
		this.company = this.page.add_field({
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
			change: () => this.clear(),
		});
		this.from_date = this.page.add_field({
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.month_start(last_month),
			change: () => this.clear(),
		});
		this.to_date = this.page.add_field({
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.month_end(last_month),
			change: () => this.clear(),
		});

		const $actions = $(`
			<div class="form-group col-md-3 vat-annexure-actions">
				<button class="btn btn-primary btn-sm btn-view">${__("View")}</button>
				<button class="btn btn-default btn-sm btn-export"
					title="${__("Download the RRA workbook with every available sheet filled")}">
					${frappe.utils.icon("down-arrow", "xs")} ${__("Export")}
				</button>
			</div>
		`).appendTo(this.page.page_form);
		$actions.find(".btn-view").on("click", () => this.view());
		$actions.find(".btn-export").on("click", () => this.export());

		frappe.call({ method: `${VAT_ANNEXURE_API}.get_sheets` }).then((r) => {
			const sheets = r.message || [];
			this.sheet.df.options = sheets;
			this.sheet.refresh();
			if (sheets.length) this.sheet.set_value(sheets[0].value);
		});

		// Restricted users only have one company: preselect it
		frappe.call({ method: "jalipartners.utils.get_user_permitted_company" }).then((r) => {
			if (r.message && !this.company.get_value()) this.company.set_value(r.message);
		});
	}

	get_filters() {
		const filters = {
			company: this.company.get_value(),
			from_date: this.from_date.get_value(),
			to_date: this.to_date.get_value(),
		};
		if (!filters.company || !filters.from_date || !filters.to_date) {
			frappe.msgprint(__("Select a company, a From Date and a To Date."));
			return null;
		}
		if (filters.from_date > filters.to_date) {
			frappe.msgprint(__("From Date must be on or before To Date."));
			return null;
		}
		return filters;
	}

	view() {
		const filters = this.get_filters();
		if (!filters) return;
		const sheet = this.sheet.get_value();
		if (!sheet) {
			frappe.msgprint(__("Select a sheet."));
			return;
		}
		this.show_message(__("Loading..."));
		frappe
			.call({ method: `${VAT_ANNEXURE_API}.get_annexure`, args: { sheet, ...filters } })
			.then((r) => {
				this.data = r.message;
				this.render();
			})
			.catch(() => this.show_message(__("Could not load the annexure.")));
	}

	export() {
		const filters = this.get_filters();
		if (!filters) return;
		// Count rows first, so an empty period shows a message instead of an error page
		frappe
			.call({ method: `${VAT_ANNEXURE_API}.get_export_summary`, args: filters, freeze: true })
			.then((r) => {
				const counts = r.message || [];
				if (!counts.some((s) => s.rows)) {
					frappe.msgprint(__("Nothing to export for this period."));
					return;
				}
				const query = new URLSearchParams(filters).toString();
				window.open(`/api/method/${VAT_ANNEXURE_API}.download_annexure?${query}`);
				frappe.show_alert({
					message: counts.map((s) => __("{0}: {1} rows", [s.label, s.rows])).join(", "),
					indicator: "green",
				});
			});
	}

	clear() {
		if (!this.data) return;
		this.data = null;
		this.show_message(__("Filters changed. Click View to refresh."));
	}

	show_message(message) {
		this.$body.html(`<div class="text-muted vat-annexure-message">${message}</div>`);
	}

	fmt_amount(value) {
		return format_currency(value, this.data.currency, 2);
	}

	fmt_cell(row, col) {
		const esc = frappe.utils.escape_html;
		const value = row[col.field];
		if (col.kind === "amount") return this.fmt_amount(value);
		if (col.link && row._doctype && row._name) {
			const link = frappe.utils.get_form_link(row._doctype, row._name);
			return `<a href="${link}" title="${esc(row._name)}">${esc(value ?? "")}</a>`;
		}
		return esc(value ?? "");
	}

	render() {
		const d = this.data;
		const esc = frappe.utils.escape_html;
		const amount_cls = (c) => (c.kind === "amount" ? "text-right" : "");
		const parts = [];

		const headlines = d.columns
			.filter((c) => c.headline)
			.map((c) => `<div>${esc(c.label)}: <b>${this.fmt_amount(d.totals[c.field])}</b></div>`)
			.join("");
		parts.push(`
			<div class="vat-annexure-summary">
				<div><b>${esc(d.label)}</b> ${__("sheet")}</div>
				<div>${__("{0} rows", [`<b>${d.rows.length}</b>`])}</div>
				${headlines}
			</div>
		`);

		if (d.warnings.length) {
			parts.push(`
				<div class="alert alert-warning vat-annexure-warnings">
					<b>${__("Check before filing")}</b>
					<ul>${d.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>
				</div>
			`);
		}

		if (d.rows.length) {
			const head = d.columns.map((c) => `<th class="${amount_cls(c)}">${esc(c.label)}</th>`).join("");
			const body = d.rows
				.map(
					(row) =>
						`<tr>${d.columns
							.map((c) => `<td class="${amount_cls(c)}">${this.fmt_cell(row, c)}</td>`)
							.join("")}</tr>`
				)
				.join("");
			const foot = d.columns
				.map((c, i) => {
					if (c.kind === "amount") {
						return `<td class="text-right">${this.fmt_amount(d.totals[c.field])}</td>`;
					}
					return i === 0 ? `<td>${__("Total")}</td>` : "<td></td>";
				})
				.join("");
			parts.push(`
				<div class="vat-annexure-table-wrap">
					<table class="table table-bordered table-hover vat-annexure-table">
						<thead><tr>${head}</tr></thead>
						<tbody>${body}</tbody>
						<tfoot><tr>${foot}</tr></tfoot>
					</table>
				</div>
			`);
		} else {
			parts.push(
				`<div class="text-muted vat-annexure-message">${__("No rows for this sheet in this period.")}</div>`
			);
		}

		if (d.excluded.length) {
			const rows = d.excluded
				.map(
					(x) => `<tr>
						<td><a href="${frappe.utils.get_form_link(x.doctype, x.name)}">${esc(x.name)}</a>
							${x.note ? ` <span class="text-muted">(${esc(x.note)})</span>` : ""}</td>
						<td>${frappe.datetime.str_to_user(x.date)}</td>
						<td>${esc(x.party || "")}</td>
						<td class="text-right">${this.fmt_amount(x.amount)}</td>
					</tr>`
				)
				.join("");
			parts.push(`
				<div class="vat-annexure-excluded">
					<h5>${esc(d.excluded_title)} (${d.excluded.length})</h5>
					<p class="text-muted small">${esc(d.excluded_help)}</p>
					<table class="table table-bordered table-sm">
						<thead><tr>
							<th>${__("Document")}</th><th>${__("Date")}</th>
							<th>${__("Party")}</th><th class="text-right">${__("Grand Total")}</th>
						</tr></thead>
						<tbody>${rows}</tbody>
					</table>
				</div>
			`);
		}

		this.$body.html(parts.join(""));
	}

	add_styles() {
		if (document.getElementById("vat-annexure-css")) return;
		$(`<style id="vat-annexure-css">
			.vat-annexure-actions { display: flex; gap: var(--margin-sm); align-items: flex-start; }
			.vat-annexure-body { padding: var(--padding-md) 0; }
			.vat-annexure-message { padding: var(--padding-lg) 0; }
			.vat-annexure-summary { display: flex; flex-wrap: wrap; gap: var(--margin-xl); margin-bottom: var(--margin-md); }
			.vat-annexure-warnings ul { margin: var(--margin-xs) 0 0; padding-left: var(--padding-lg); }
			.vat-annexure-table-wrap { overflow: auto; max-height: 65vh; border: 1px solid var(--border-color); border-radius: var(--border-radius); }
			.vat-annexure-table { margin: 0; font-size: var(--text-sm); }
			.vat-annexure-table th { position: sticky; top: 0; background: var(--subtle-fg); white-space: nowrap; z-index: 1; }
			.vat-annexure-table td { white-space: nowrap; }
			.vat-annexure-table tfoot td { position: sticky; bottom: 0; background: var(--subtle-fg); font-weight: 600; }
			.vat-annexure-excluded { margin-top: var(--margin-xl); }
		</style>`).appendTo("head");
	}
}
