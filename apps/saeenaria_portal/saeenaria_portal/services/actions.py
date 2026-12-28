"""Actions services; authorization is enforced inside each operation."""

import csv
import hashlib
import io
import json
import re

import frappe
from frappe.utils import get_datetime, getdate, today

from saeenaria_portal.csv_safety import safe_csv_cell
from saeenaria_portal.permissions import admin
from saeenaria_portal.user_names import display_name


def timing_status(row, date=None):
    date = getdate(date or today())
    if row.status == "Cancelled":
        return "Cancelled"
    if row.status == "Completed":
        if not row.completed_at or not row.completion_due_date:
            return "Unknown"
        return (
            "On Time" if getdate(row.completed_at) <= getdate(row.completion_due_date) else "Late"
        )
    due = getdate(row.due_date)
    return "Overdue" if due < date else "Due Today" if due == date else "Upcoming"


def dashboard(domain=None, start=None, end=None, is_demo=0, mine=None, responsible=None):
    user = frappe.session.user
    if user == "Guest":
        frappe.throw("ورود لازم است", frappe.PermissionError)
    mine = True if mine in (None, "") else bool(int(mine))
    filters = {"is_demo": int(is_demo or 0)}
    if mine:
        filters["responsible"] = user
    elif responsible:
        # Optional report filter; record permissions still apply through get_list.
        filters["responsible"] = responsible
    if domain:
        filters["domain"] = domain
    if start and end:
        if getdate(start) > getdate(end):
            frappe.throw("بازه تاریخ نادرست است")
        filters["due_date"] = ["between", [getdate(start), getdate(end)]]
    elif start:
        filters["due_date"] = [">=", getdate(start)]
    elif end:
        filters["due_date"] = ["<=", getdate(end)]
    people_filters = dict(filters)
    if not mine:
        people_filters.pop("responsible", None)
    responsible_ids = frappe.get_list(
        "Portal Action",
        filters=people_filters,
        fields=["responsible"],
        group_by="responsible",
        limit_page_length=0,
    )
    actions = frappe.get_list(
        "Portal Action",
        filters=filters,
        fields=[
            "name",
            "title",
            "description",
            "domain",
            "responsible",
            "priority",
            "start_date",
            "due_date",
            "status",
            "progress",
            "obstacle",
            "result",
            "is_demo",
            "modified",
            "completed_at",
            "completed_by",
            "completion_due_date",
            "schedule_key",
            "require_manager_review",
            "review_requested",
        ],
        order_by="due_date asc",
        limit_page_length=500,
    )
    from saeenaria_portal.automatic_work import automatic_source

    # Reuse documents for filtering and permission checks within this request.
    action_docs = {row.name: frappe.get_doc("Portal Action", row.name) for row in actions}
    actions = [row for row in actions if not automatic_source(action_docs[row.name])]
    reviews = (
        {
            row.source_name: row.status
            for row in frappe.get_all(
                "Portal Activity Review",
                filters={
                    "source_type": "Portal Action",
                    "source_name": ["in", [a.name for a in actions]],
                },
                fields=["source_name", "status"],
            )
        }
        if actions
        else {}
    )
    action_domains = {
        name: frappe.db.get_value("Portal Domain", name, "title")
        for name in {row.domain for row in actions}
    }
    user_ids = {value for row in actions for value in (row.responsible, row.completed_by) if value}
    user_ids.update(row.responsible for row in responsible_ids if row.responsible)
    user_names = (
        {
            row.name: row.full_name or "کاربر بدون نام"
            for row in frappe.get_all(
                "User",
                filters={"name": ["in", list(user_ids)]},
                fields=["name", "full_name"],
                limit_page_length=0,
            )
        }
        if user_ids
        else {}
    )
    user_names.update({"Administrator": "مدیر سامانه", "Guest": "مهمان"})
    from saeenaria_portal.attachments import action_files, editable

    for row in actions:
        row["attachments"] = action_files(action_docs[row.name])
        row["can_attach"] = editable(action_docs[row.name])
        from saeenaria_portal.review_policy import required

        row["review_status"] = reviews.get(row.name) or (
            "Pending" if required(action_docs[row.name]) and row.progress else "Not Required"
        )
        row["responsible_name"] = (
            user_names.get(row.responsible, "کاربر بدون نام") if row.responsible else "ثبت نشده"
        )
        row["completed_by_name"] = (
            user_names.get(row.completed_by, "کاربر بدون نام") if row.completed_by else None
        )
        row["domain_title"] = action_domains.get(row.domain)
        row["timing_status"] = timing_status(row)
        row["can_update"] = bool((admin(user) or row.responsible == user))
    return {
        "domains": frappe.get_list(
            "Portal Domain", fields=["name", "title"], limit_page_length=100
        ),
        "actions": actions,
        "responsibles": sorted(
            [
                {
                    "name": row.responsible,
                    "full_name": user_names.get(row.responsible, "کاربر بدون نام"),
                }
                for row in responsible_ids
                if row.responsible
            ],
            key=lambda row: row["full_name"],
        ),
        "user": user,
        "mine": mine,
        "today": today(),
    }


def update_progress(
    name, status, progress, result="", obstacle="", expected_modified=None, request_review=0
):
    doc = frappe.get_doc("Portal Action", name)
    if not admin(frappe.session.user) and doc.responsible != frappe.session.user:
        frappe.throw("فقط مسئول اقدام می‌تواند پیشرفت آن را ثبت کند", frappe.PermissionError)
    if not expected_modified or get_datetime(expected_modified) != get_datetime(doc.modified):
        frappe.throw(
            "این اقدام تغییر کرده است؛ گزارش را تازه‌سازی و دوباره تلاش کنید",
            frappe.TimestampMismatchError,
        )
    if status not in ("Open", "In Progress", "Blocked", "Completed"):
        frappe.throw("وضعیت انتخاب‌شده مجاز نیست")
    doc.status, doc.progress, doc.result, doc.obstacle = (
        status,
        progress,
        result,
        obstacle,
    )
    if int(request_review or 0):
        doc.review_requested = 1
    # Assignment authorizes this narrow progress operation even when the user's
    # Desk role is read-only. Document validation still restricts every field.
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "timing_status": timing_status(doc)}


def save_action(data):
    data = frappe.parse_json(data)
    if not isinstance(data, dict):
        frappe.throw("اطلاعات اقدام نامعتبر است")
    allowed = {
        "title",
        "description",
        "domain",
        "responsible",
        "priority",
        "start_date",
        "due_date",
        "status",
        "progress",
        "obstacle",
        "result",
        "is_demo",
        "allow_external_responsible",
        "require_manager_review",
    }
    values = {key: value for key, value in data.items() if key in allowed}
    if data.get("name"):
        doc = frappe.get_doc("Portal Action", data["name"])
        doc.check_permission("write")
        doc.update(values)
        doc.save()
    else:
        title = values.get("title")
        if not isinstance(title, str) or not title.strip():
            frappe.throw("لطفاً عنوان کار را وارد کنید")
        values["title"] = title.strip()
        request_key = data.get("request_key")
        if request_key is None:
            # Keep older API clients compatible; the portal always supplies a key.
            return frappe.get_doc({"doctype": "Portal Action", **values}).insert().name
        if not isinstance(request_key, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", request_key
        ):
            frappe.throw("شناسه درخواست ثبت نامعتبر است؛ صفحه را تازه کنید")
        user = frappe.session.user
        submission_key = hashlib.sha256((user + ":" + request_key).encode()).hexdigest()
        submission_hash = hashlib.sha256(
            json.dumps(values, sort_keys=True, ensure_ascii=False, default=str).encode()
        ).hexdigest()

        def existing_submission(lock=False):
            name = frappe.db.get_value(
                "Portal Action", {"submission_key": submission_key}, "name", for_update=lock
            )
            if not name:
                return None
            saved = frappe.get_doc("Portal Action", name)
            saved.check_permission("read")
            if saved.owner != user or saved.submission_hash != submission_hash:
                frappe.throw(
                    "این درخواست قبلاً با شناسه «"
                    + name
                    + "» ثبت شده است. برای تغییر، همان کار را ویرایش کنید؛ کار تازه‌ای ساخته نشد."
                )
            return name

        existing = existing_submission()
        if existing:
            return existing
        savepoint = "action_submit_" + frappe.generate_hash(length=12)
        frappe.db.savepoint(savepoint)
        try:
            doc = frappe.get_doc(
                {
                    "doctype": "Portal Action",
                    **values,
                    "submission_key": submission_key,
                    "submission_hash": submission_hash,
                }
            ).insert()
        except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
            frappe.db.rollback(save_point=savepoint)
            existing = existing_submission(lock=True)
            if not existing:
                raise
            frappe.clear_last_message()
            return existing
    return doc.name


def management(domain=None, is_demo=0):
    filters = {"is_demo": int(is_demo or 0)}
    if domain:
        filters["domain"] = domain
    result = {
        "reports": frappe.get_list(
            "Portal Report",
            filters={**filters, "inventory_snapshot": ["is", "not set"]},
            fields=[
                "name",
                "title",
                "domain",
                "status",
                "achievements",
                "obstacles",
                "management_comment",
                "next_plan",
                "period_start",
                "period_end",
                "is_demo",
            ],
            limit_page_length=100,
        ),
        "decisions": frappe.get_list(
            "Portal Decision",
            filters=filters,
            fields=[
                "name",
                "title",
                "domain",
                "request",
                "response",
                "status",
                "due_date",
                "responded_at",
                "responded_by",
                "is_demo",
            ],
            order_by="modified desc",
            limit_page_length=100,
        ),
    }
    for decision in result["decisions"]:
        decision["responded_by_name"] = (
            display_name(decision.responded_by) if decision.responded_by else None
        )
    return result


def calendar_holidays(start, end):
    if frappe.session.user == "Guest":
        frappe.throw("ورود لازم است", frappe.PermissionError)
    start, end = getdate(start), getdate(end)
    if end < start or (end - start).days > 400:
        frappe.throw("بازه تقویم نامعتبر است")
    return frappe.get_all(
        "Portal Holiday",
        filters={"enabled": 1, "date": ["between", [start, end]]},
        fields=["date", "title"],
        limit_page_length=400,
    )


def export_actions(
    names, domain=None, start=None, end=None, is_demo=0, mine=None, responsible=None
):
    """Export only requested rows still visible under the caller's current scope."""
    names = frappe.parse_json(names) if isinstance(names, str) else names
    if (
        not isinstance(names, list)
        or len(names) > 500
        or any(not isinstance(name, str) for name in names)
    ):
        frappe.throw("فهرست اقدامات نامعتبر است")
    selected = set(names)
    result = dashboard(
        domain=domain, start=start, end=end, is_demo=is_demo, mine=mine, responsible=responsible
    )
    rows = [row for row in result["actions"] if row.name in selected]
    if {row.name for row in rows} != selected:
        frappe.throw(
            "دسترسی یا فیلتر اقدامات تغییر کرده است؛ گزارش را تازه کنید",
            frappe.PermissionError,
        )
    labels = {
        "Open": "شروع‌نشده",
        "In Progress": "در حال انجام",
        "Blocked": "دارای مانع",
        "Completed": "تکمیل‌شده",
        "Cancelled": "لغوشده",
    }
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["عنوان", "شرح اقدام", "حوزه", "مسئول", "موعد", "وضعیت", "پیشرفت", "نوع داده"])
    for row in rows:
        writer.writerow(
            [
                safe_csv_cell(value)
                for value in (
                    row.title,
                    row.description,
                    row.domain_title,
                    row.responsible_name,
                    row.due_date,
                    labels.get(row.status, row.status),
                    row.progress,
                    "آزمایشی" if row.is_demo else "واقعی",
                )
            ]
        )
    frappe.local.response.update(
        {
            "type": "download",
            "filename": "portal-actions.csv",
            "filecontent": ("\ufeff" + stream.getvalue()).encode("utf-8"),
            "content_type": "text/csv; charset=utf-8",
        }
    )
