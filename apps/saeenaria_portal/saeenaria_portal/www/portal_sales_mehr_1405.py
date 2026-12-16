"""Frozen Mehr 1405 financial review; the live sales report remains independent."""

from pathlib import Path

import frappe

from saeenaria_portal.sales_reports.service import require_access

no_cache = 1
REPORT_ROUTE = "/portal-sales/commission-1405-07"


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=" + REPORT_ROUTE
        raise frappe.Redirect
    require_access()
    from saeenaria_portal.account_header import add_context

    add_context(context)
    context.no_cache = 1


@frappe.whitelist()
def download_workbook():
    require_access()
    path = Path(__file__).parent.parent / "sales_reports" / "archives" / "mehr-1405-commission-kpi.xlsx"
    frappe.local.response.filename = "Mehr-1405-Commission-KPI.xlsx"
    frappe.local.response.filecontent = path.read_bytes()
    frappe.local.response.type = "binary"
    frappe.local.response.display_content_as = "attachment"
