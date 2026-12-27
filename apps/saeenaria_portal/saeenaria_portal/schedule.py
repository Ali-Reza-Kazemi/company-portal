import datetime

import frappe
import jdatetime
from frappe.utils import getdate, today


def next_workday(date, holidays):
    date = getdate(date)
    while date.weekday() in (3,4) or date in holidays:
        date += datetime.timedelta(days=1)
    return date


def nominal_dates(template, start, end):
    date = getdate(start)
    while date <= getdate(end):
        jalali = jdatetime.date.fromgregorian(date=date)
        if template.frequency == "Daily" or (template.frequency == "Weekly" and date.weekday() == template.weekday) or (template.frequency == "Monthly" and jalali.day == template.day_of_month) or (template.frequency == "Semiannual" and jalali.month in (1,7) and jalali.day == template.day_of_month) or (template.frequency == "Quarterly" and jalali.month in (1,4,7,10) and jalali.day == template.day_of_month):
            yield date
        date += datetime.timedelta(days=1)

@frappe.whitelist(methods=["POST"])
def generate(start=None, end=None):
    from saeenaria_portal.permissions import admin
    if not admin(frappe.session.user):
        frappe.throw("تولید برنامه فقط برای مدیر سامانه مجاز است",frappe.PermissionError)
    from saeenaria_portal.work_settings import paused
    if paused():
        return {"created": 0, "paused": True}
    start, end = getdate(start or today()), getdate(end or today())
    from saeenaria_portal.work_settings import start_date
    if start_date():
        start = max(start, start_date())
    if start > end:
        return {"created": 0}
    if end < start or (end-start).days > 366:
        frappe.throw("بازه تولید باید حداکثر یک سال باشد")
    holidays = {getdate(d) for d in frappe.get_all("Portal Holiday",filters={"enabled":1},pluck="date")}
    created = 0
    for t in frappe.get_all("Portal Template",filters={"enabled":1},fields=["*"]):
        from saeenaria_portal.automatic_work import automatic_template
        if not t.responsible or automatic_template(t.name):
            continue
        for nominal in nominal_dates(t,start,end):
            if t.frequency == "Daily" and (nominal.weekday() in (3,4) or nominal in holidays):
                continue
            begins = next_workday(nominal,holidays)
            due = next_workday(begins + datetime.timedelta(days=int(t.get("preparation_days") or 0)),holidays)
            key = f"{t.name}:{nominal.isoformat()}"
            if t.name == "INVPLAN-forecast":
                from saeenaria_portal.purchase_reports.workflow_math import month_bounds
                target = month_bounds(nominal)[1] + datetime.timedelta(days=1)
                key = f"{t.name}:{target.isoformat()}"
            if frappe.db.exists("Portal Action",{"schedule_key":key,"require_manager_review":int(t.get("require_manager_review") or 0)}):
                continue
            try:
                action = {"doctype":"Portal Action","title":t.title,"description":t.description,"domain":t.domain,"responsible":t.responsible,"due_date":due,"start_date":begins,"schedule_key":key,"require_manager_review":int(t.get("require_manager_review") or 0)}
                if t.get("metric"):
                    from saeenaria_portal.metrics import metric_period_bounds
                    metric = frappe.get_doc("Portal Metric", t.metric)
                    action.update({"metric": metric.name, "metric_period_start": metric_period_bounds(metric.frequency or "Monthly", due)[0], "metric_period_end": metric_period_bounds(metric.frequency or "Monthly", due)[1]})
                frappe.get_doc(action).insert()
                created += 1
            except frappe.DuplicateEntryError:
                pass
    return {"created":created}

def generate_today():
    generate()
