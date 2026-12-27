"""Explicit review requirements and employee-initiated requests."""

import frappe
from frappe.utils import cint, get_datetime

from saeenaria_portal.permissions import can_assign

SOURCES = {"Portal Action", "Portal Record", "Portal Metric Value", "Portal Report"}


def required(doc):
    from saeenaria_portal.automatic_work import automatic_source

    if automatic_source(doc):
        return False
    if cint(doc.get("require_manager_review")) or cint(doc.get("review_requested")):
        return True
    if doc.doctype == "Portal Metric Value" and doc.get("metric"):
        return bool(frappe.db.get_value("Portal Metric", doc.metric, "require_manager_review"))
    return False


def validate_policy(doc):
    if doc.doctype not in SOURCES | {"Portal Template", "Portal Metric"}:
        return
    before = doc.get_doc_before_save()
    user = frappe.session.user
    old = cint(before.get("require_manager_review")) if before else 0
    if cint(doc.get("require_manager_review")) != old and not can_assign(user, doc.domain):
        frappe.throw("تعیین یا حذف الزام تأیید فقط برای مدیر حوزه مجاز است", frappe.PermissionError)
    if doc.doctype in SOURCES:
        requested = cint(doc.get("review_requested"))
        previous = cint(before.get("review_requested")) if before else 0
        if previous and not requested:
            frappe.throw("درخواست تأیید ثبت‌شده قابل حذف نیست", frappe.PermissionError)
        employee = doc.get("responsible") or doc.owner or user
        if requested != previous and user != employee and not can_assign(user, doc.domain):
            frappe.throw("درخواست تأیید فقط برای صاحب فعالیت مجاز است", frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def request_review(source_type, source_name, expected_modified):
    if source_type not in SOURCES or frappe.session.user == "Guest":
        frappe.throw("نوع فعالیت یا دسترسی نامعتبر است", frappe.PermissionError)
    frappe.db.get_value(source_type, source_name, "name", for_update=True)
    doc = frappe.get_doc(source_type, source_name)
    employee = doc.get("responsible") or doc.owner
    if employee != frappe.session.user:
        frappe.throw("فقط صاحب فعالیت می‌تواند درخواست بررسی بدهد", frappe.PermissionError)
    if get_datetime(doc.modified) != get_datetime(expected_modified):
        frappe.throw("فعالیت تغییر کرده؛ صفحه را تازه کنید", frappe.TimestampMismatchError)
    from saeenaria_portal.automatic_work import automatic_source

    if automatic_source(doc):
        frappe.throw("خروجی خودکار نیاز به تأیید انسانی ندارد")
    if doc.doctype == "Portal Report" and doc.status == "Draft":
        frappe.throw("ابتدا گزارش را ارسال کنید")
    doc.db_set("review_requested", 1)
    from saeenaria_portal.reviews import sync

    frappe.local.portal_review_resubmit = (source_type, source_name)
    try:
        sync(doc)
    finally:
        frappe.local.portal_review_resubmit = None
    doc.add_comment("Info", "درخواست صریح کارمند برای بررسی مدیر")
    return "درخواست بررسی مدیر ثبت شد."
