"""Read-only management prototype using the existing portal action service."""
import frappe
import jdatetime
from frappe.utils import cint, getdate, get_datetime

from saeenaria_portal.permissions import admin, roles
from saeenaria_portal.services.actions import dashboard

STATUS = {"Open": "شروع‌نشده", "In Progress": "در حال انجام", "Blocked": "دارای مانع", "Completed": "تکمیل‌شده", "Cancelled": "لغوشده"}
REVIEW = {"Not Required": "بی‌نیاز از تأیید", "Pending": "در انتظار بررسی", "Approved": "تأییدشده", "Returned": "برگشت برای اصلاح", "Cancelled": "لغوشده"}
TIMING = {"On Time": "انجام در موعد", "Late": "انجام با تأخیر", "Overdue": "عقب‌افتاده", "Due Today": "موعد امروز", "Upcoming": "موعد آینده", "Cancelled": "لغوشده", "Unknown": "زمان تکمیل نامشخص"}


def jalali_date(value):
    return jdatetime.date.fromgregorian(date=getdate(value)).strftime("%Y/%m/%d") if value else None


def jalali_timestamp(value):
    # Preserve the recorded system-local wall time, without inventing a timezone conversion.
    return jdatetime.datetime.fromgregorian(datetime=get_datetime(value)).strftime("%Y/%m/%d %H:%M:%S") if value else None


def execute(filters=None):
    user = frappe.session.user
    if user == "Guest" or not (admin(user) or "Company Director" in roles(user)):
        frappe.throw("این گزارش مدیریتی است", frappe.PermissionError)
    # Keep Frappe's report permission even for direct Python execution.
    frappe.has_permission("Portal Action", "report", throw=True)
    filters = frappe._dict(filters or {})
    result = dashboard(domain=filters.get("domain"), start=filters.get("from_date"),
                       end=filters.get("to_date"), is_demo=cint(filters.get("is_demo")),
                       mine=0, responsible=filters.get("responsible"))
    columns = [
        {"fieldname": "action", "label": "شناسه اقدام", "fieldtype": "Link", "options": "Portal Action", "width": 130},
        {"fieldname": "title", "label": "عنوان", "fieldtype": "Data", "width": 260},
        {"fieldname": "domain_title", "label": "حوزه", "fieldtype": "Data", "width": 190},
        {"fieldname": "responsible_name", "label": "مسئول", "fieldtype": "Data", "width": 160},
        {"fieldname": "due_date", "label": "موعد", "fieldtype": "Data", "width": 110},
        {"fieldname": "status", "label": "وضعیت اقدام", "fieldtype": "Data", "width": 120},
        {"fieldname": "progress", "label": "پیشرفت", "fieldtype": "Percent", "width": 100},
        {"fieldname": "review_status", "label": "وضعیت بررسی", "fieldtype": "Data", "width": 150},
        {"fieldname": "timing_status", "label": "انجام در موعد", "fieldtype": "Data", "width": 150},
        {"fieldname": "completed_at", "label": "زمان ثبت تکمیل", "fieldtype": "Data", "width": 175},
        {"fieldname": "completion_due_date", "label": "موعد هنگام تکمیل", "fieldtype": "Data", "width": 140},
        {"fieldname": "result", "label": "نتیجه", "fieldtype": "Data", "width": 230},
        {"fieldname": "obstacle", "label": "مانع", "fieldtype": "Data", "width": 200},
        {"fieldname": "description", "label": "شرح اقدام", "fieldtype": "Data", "width": 260},
        {"fieldname": "data_kind", "label": "نوع داده", "fieldtype": "Data", "width": 100},
    ]
    data = []
    for row in result["actions"]:
        data.append(dict(action=row.name, title=row.title, domain_title=row.domain_title,
            responsible_name=row.responsible_name, due_date=jalali_date(row.due_date),
            status=STATUS.get(row.status, row.status), progress=row.progress,
            review_status=REVIEW.get(row.review_status, "بررسی ثبت نشده"),
            timing_status=TIMING.get(row.timing_status, row.timing_status),
            completed_at=jalali_timestamp(row.completed_at), completion_due_date=jalali_date(row.completion_due_date),
            result=row.result, obstacle=row.obstacle, description=row.description,
            data_kind="آزمایشی" if row.is_demo else "واقعی"))
    summary = [{"label": "کل اقدامات نمایش‌داده‌شده", "value": len(data), "datatype": "Int"}]
    for key in ("Due Today", "Overdue", "On Time", "Late"):
        summary.append({"label": TIMING[key], "value": sum(row.timing_status == key for row in result["actions"]), "datatype": "Int"})
    message = "نمونه مدیریتی فقط‌خواندنی؛ همان قواعد کارتابل و سقف دریافت ۵۰۰ رکورد اعمال می‌شود. خروجی‌های خودکار از تکالیف انسانی کنار گذاشته می‌شوند. شمارها مربوط به نتیجه فیلترهای اصلی‌اند. تاریخ‌های گزارش و خروجی شمسی و زمان ثبت تکمیل به ساعت سامانه است."
    return columns, data, message, None, summary
