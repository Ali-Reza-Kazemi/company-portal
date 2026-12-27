import frappe
import jdatetime
from datetime import timedelta
from frappe.utils import getdate, now_datetime, flt


def metric_period_bounds(frequency, value):
    """Return Gregorian start/end dates for a metric period containing value."""
    value = getdate(value)
    jalali = jdatetime.date.fromgregorian(date=value)
    if frequency == "Daily":
        return value, value
    if frequency == "Weekly":
        start = value - timedelta(days=value.weekday())
        return start, start + timedelta(days=6)
    if frequency == "Quarterly":
        quarter_month = ((jalali.month - 1) // 3) * 3 + 1
        start_j = jdatetime.date(jalali.year, quarter_month, 1)
        next_month = quarter_month + 3
        next_j = jdatetime.date(
            jalali.year + (1 if next_month > 12 else 0), ((next_month - 1) % 12) + 1, 1
        )
        return start_j.togregorian(), next_j.togregorian() - timedelta(days=1)
    start_j = jdatetime.date(jalali.year, jalali.month, 1)
    if jalali.month == 12:
        next_j = jdatetime.date(jalali.year + 1, 1, 1)
    else:
        next_j = jdatetime.date(jalali.year, jalali.month + 1, 1)
    return start_j.togregorian(), next_j.togregorian() - timedelta(days=1)


def sync_action_metric(doc, method=None):
    """Persist a completed metric-linked action into its Portal Metric Value."""
    if doc.doctype != "Portal Action" or not doc.get("metric") or doc.get("status") != "Completed":
        return
    if doc.get("metric_actual") in (None, ""):
        return
    metric = frappe.get_doc("Portal Metric", doc.metric)
    if metric.domain != doc.domain:
        frappe.throw("حوزه فعالیت و شاخص مستقیم باید یکسان باشد")
    period_start, period_end = metric_period_bounds(metric.frequency or "Monthly", doc.due_date)
    if doc.get("metric_period_start") != period_start:
        frappe.db.set_value(
            "Portal Action", doc.name, "metric_period_start", period_start, update_modified=False
        )
    if doc.get("metric_period_end") != period_end:
        frappe.db.set_value(
            "Portal Action", doc.name, "metric_period_end", period_end, update_modified=False
        )
    is_demo = int(doc.get("is_demo") or 0)
    dedup_key = (
        __import__("hashlib")
        .sha256(f"{metric.name}|{period_start}|{period_end}|{is_demo}".encode())
        .hexdigest()
    )
    source = f"فعالیت مستقیم: {doc.name}"
    existing = frappe.db.get_value(
        "Portal Metric Value", {"dedup_key": dedup_key}, ["name", "source"], as_dict=True
    )
    if existing and existing.source and not existing.source.startswith("فعالیت مستقیم:"):
        frappe.throw("برای این شاخص و دوره قبلاً منبع دیگری ثبت شده است؛ مقدار موجود را بررسی کنید")
    values = {
        "domain": doc.domain,
        "metric": metric.name,
        "period_start": period_start,
        "period_end": period_end,
        "data_status": "Valid",
        "actual": flt(doc.metric_actual),
        "source": source,
        "source_updated_at": now_datetime(),
        "is_demo": is_demo,
        "responsible": doc.responsible,
    }
    if existing:
        value_doc = frappe.get_doc("Portal Metric Value", existing.name)
        value_doc.update(values)
    else:
        value_doc = frappe.get_doc({"doctype": "Portal Metric Value", **values})
    # Only this in-process document may inherit the action's responsible user.
    # Keep the session identity and all other validation/target checks intact.
    previous_sync = getattr(frappe.local, "portal_action_metric_sync", None)
    frappe.local.portal_action_metric_sync = value_doc
    try:
        value_doc.save(ignore_permissions=True)
    finally:
        frappe.local.portal_action_metric_sync = previous_sync


def ratio(numerator, denominator, percent=True):
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator * (100 if percent else 1)


def forecast_error(forecast, actual):
    if len(forecast) != len(actual) or any(v is None for v in [*forecast, *actual]):
        return None
    return ratio(sum(abs(f - a) for f, a in zip(forecast, actual)), sum(actual))


def signal(actual, target, direction, status, metric):
    if status == "Missing" or actual is None:
        return "Missing"
    if target is None:
        return "No Target"
    if status == "Provisional":
        return "Provisional"
    if not metric.thresholds_configured:
        return "No Thresholds"
    if direction == "Higher":
        return (
            "Green"
            if actual >= metric.green_threshold
            else "Red"
            if actual <= metric.red_threshold
            else "Amber"
        )
    return (
        "Green"
        if actual <= metric.green_threshold
        else "Red"
        if actual >= metric.red_threshold
        else "Amber"
    )


@frappe.whitelist()
def overview(domain=None, start=None, end=None, is_demo=0, responsible=None):
    filters = {"is_demo": int(is_demo or 0)}
    if responsible:
        filters["responsible"] = responsible
    if domain:
        filters["domain"] = domain
    if start:
        filters["period_start"] = [">=", getdate(start)]
    if end:
        filters["period_end"] = ["<=", getdate(end)]
    rows = frappe.get_list(
        "Portal Metric Value",
        filters=filters,
        fields=["*"],
        order_by="period_end desc",
        limit_page_length=500,
    )
    output = []
    for row in rows:
        metric = frappe.get_doc("Portal Metric", row.metric)
        metric.check_permission("read")
        actual = None if row.data_status == "Missing" else row.actual
        target = row.target if row.has_target else None
        previous = frappe.get_list(
            "Portal Metric Value",
            filters={
                "responsible": row.responsible or ["is", "not set"],
                "metric": row.metric,
                "period_end": ["<", row.period_start],
                "is_demo": row.is_demo,
            },
            fields=["actual", "data_status"],
            order_by="period_end desc",
            limit_page_length=1,
        )
        prior = previous[0].actual if previous and previous[0].data_status != "Missing" else None
        output.append(
            dict(
                responsible=row.responsible,
                responsible_name=frappe.db.get_value("User", row.responsible, "full_name")
                if row.responsible
                else "ثبت نشده",
                name=row.name,
                title=metric.title,
                domain=row.domain,
                unit=metric.unit,
                actual=actual,
                target=target,
                change=None if actual is None or prior is None else actual - prior,
                signal=signal(actual, target, metric.direction, row.data_status, metric),
                data_status=row.data_status,
                source=row.source or metric.source,
                updated_at=row.source_updated_at,
                period_start=row.period_start,
                period_end=row.period_end,
            )
        )
    return output


@frappe.whitelist()
def people(domain=None, is_demo=0):
    if frappe.session.user == "Guest":
        frappe.throw("ورود لازم است", frappe.PermissionError)
    filters = {"is_demo": int(is_demo or 0)}
    if domain:
        filters["domain"] = domain
    rows = frappe.get_list(
        "Portal Metric Value",
        filters=filters,
        fields=["responsible"],
        group_by="responsible",
        limit_page_length=0,
    )
    return [
        {
            "name": row.responsible,
            "full_name": frappe.db.get_value("User", row.responsible, "full_name")
            or "کاربر بدون نام",
        }
        for row in rows
        if row.responsible
    ]
