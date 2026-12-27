"""Readiness switch: pause generated work, never source ingestion or definitions."""

import frappe
from frappe.utils import cint


def paused():
    return bool(
        frappe.db.exists("DocType", "Portal Work Settings")
        and cint(frappe.db.get_single_value("Portal Work Settings", "pause_automatic_work"))
    )


@frappe.whitelist()
def state():
    if frappe.session.user == "Guest":
        frappe.throw("ورود لازم است", frappe.PermissionError)
    from saeenaria_portal.permissions import admin, roles

    return {
        "paused": paused(),
        "can_manage": admin(frappe.session.user)
        or "Company Director" in roles(frappe.session.user),
    }


def start_date():
    if not frappe.db.exists("DocType", "Portal Work Settings"):
        return None
    value = frappe.db.get_single_value("Portal Work Settings", "work_start_date")
    return frappe.utils.getdate(value) if value else None
