"""Explicit, plan-checked prelaunch cleanup. Never called by migrations or scheduler."""

import hashlib
import json
from pathlib import Path

import frappe
from frappe.utils import getdate, today

from saeenaria_portal.automatic_work import automatic_source
from saeenaria_portal.permissions import admin


def require_admin():
    if not admin(frappe.session.user):
        frappe.throw("پاکسازی فقط برای مدیر سامانه مجاز است", frappe.PermissionError)


def human_evidence(doc, automatic=False):
    if doc.get("evidence") or doc.get("review_requested"):
        return True
    if frappe.db.exists("File", {"attached_to_doctype": doc.doctype, "attached_to_name": doc.name}):
        return True
    if frappe.db.exists(
        "Comment",
        {"reference_doctype": doc.doctype, "reference_name": doc.name, "comment_type": "Comment"},
    ):
        return True
    versions = {"ref_doctype": doc.doctype, "docname": doc.name}
    if automatic:
        versions["owner"] = ["!=", "Administrator"]
    else:
        versions["owner"] = doc.get("responsible") or doc.owner
    if frappe.db.exists("Version", versions):
        return True
    for review in frappe.get_all(
        "Portal Activity Review",
        filters={"source_type": doc.doctype, "source_name": doc.name},
        fields=["reviewed_by", "review_note", "status"],
    ):
        if review.reviewed_by or review.status in ("Approved", "Returned"):
            return True
        if review.review_note and review.status != "Cancelled":
            return True
    return False


def plan(cutoff=None, domains=None):
    require_admin()
    cutoff = getdate(cutoff or today())
    if cutoff > getdate(today()):
        frappe.throw("تاریخ پاکسازی نباید در آینده باشد")
    domain_filter = {"domain": ["in", domains]} if domains else {}
    targets = []
    protected = []

    def add(doc, reason):
        targets.append(
            {
                "doctype": doc.doctype,
                "name": doc.name,
                "title": doc.get("title") or doc.get("metric") or doc.name,
                "responsible": doc.get("responsible"),
                "date": str(
                    doc.get("due_date")
                    or doc.get("record_date")
                    or doc.get("period_end")
                    or doc.creation
                ),
                "modified": str(doc.modified),
                "reason": reason,
            }
        )

    for name in frappe.get_all(
        "Portal Action", filters={"due_date": ["<", cutoff], **domain_filter}, pluck="name"
    ):
        doc = frappe.get_doc("Portal Action", name)
        if (
            doc.status == "Open"
            and not any(doc.get(k) for k in ("progress", "result", "obstacle"))
            and not human_evidence(doc)
        ):
            add(doc, "overdue_without_activity")
        elif automatic_source(doc) and not human_evidence(doc, True):
            add(doc, "old_automatic_action")
    for dt in ("Portal Record", "Portal Metric Value", "Portal Report"):
        for name in frappe.get_all(dt, filters=domain_filter, pluck="name"):
            doc = frappe.get_doc(dt, name)
            if not automatic_source(doc):
                continue
            date = doc.get("record_date") or doc.get("source_updated_at") or doc.creation
            if getdate(date) >= cutoff:
                continue
            if human_evidence(doc, True) or (
                dt == "Portal Report"
                and (doc.get("management_comment") or doc.status == "Approved")
            ):
                protected.append({"doctype": dt, "name": name, "reason": "human_activity"})
                continue
            add(doc, "old_automatic_output")
    deleted = {(row["doctype"], row["name"]) for row in targets}
    # Keep snapshots referenced by any retained human report or record.
    retained_reports = frappe.get_all("Portal Report", fields=["name", "inventory_snapshot"])
    protected_snapshots = {
        row.inventory_snapshot
        for row in retained_reports
        if row.inventory_snapshot and ("Portal Report", row.name) not in deleted
    }
    snapshots = frappe.get_all(
        "Portal Inventory Snapshot", filters=domain_filter, fields=["name", "captured_at"]
    )
    retained_records = frappe.get_all("Portal Record", fields=["name", "baseline_snapshot"])
    for row in retained_records:
        if ("Portal Record", row.name) not in deleted:
            protected_snapshots.update(
                s.name for s in snapshots if s.name in (row.baseline_snapshot or "")
            )
    for row in snapshots:
        if getdate(row.captured_at) >= cutoff:
            continue
        if row.name in protected_snapshots:
            protected.append(
                {
                    "doctype": "Portal Inventory Snapshot",
                    "name": row.name,
                    "reason": "retained_reference",
                }
            )
            continue
        doc = frappe.get_doc("Portal Inventory Snapshot", row.name)
        if human_evidence(doc, True):
            protected.append({"doctype": doc.doctype, "name": row.name, "reason": "human_activity"})
            continue
        add(doc, "old_calculated_snapshot")
    targets.sort(key=lambda row: (row["doctype"], row["name"]))
    reviews = frappe.get_all(
        "Portal Activity Review",
        filters={"status": ["in", ["Pending", "Returned"]], **domain_filter},
        fields=["name", "source_type", "source_name", "modified"],
        order_by="name asc",
    )
    waive = [
        {"name": row.name, "modified": str(row.modified)}
        for row in reviews
        if (row.source_type, row.source_name) not in {(x["doctype"], x["name"]) for x in targets}
    ]
    cache_files = []
    if not domains:
        snapshot_names = {
            row["name"] for row in targets if row["doctype"] == "Portal Inventory Snapshot"
        }
        for name in ("workflow-state.json", "workflow-stock-baseline.json"):
            cache = Path(frappe.get_site_path("private", "purchase_reports", name))
            if cache.exists():
                raw = cache.read_bytes()
                if any(value.encode() in raw for value in snapshot_names):
                    cache_files.append({"name": name, "sha256": hashlib.sha256(raw).hexdigest()})
    result = {
        "site": frappe.local.site,
        "domains": domains,
        "cache_files": cache_files,
        "cutoff": str(cutoff),
        "delete": targets,
        "waive": waive,
        "protected": protected,
    }
    result["digest"] = hashlib.sha256(
        json.dumps(result, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    result["counts"] = {
        dt: sum(row["doctype"] == dt for row in targets)
        for dt in sorted({row["doctype"] for row in targets})
    }
    result["counts"]["reviews_to_waive"] = len(waive)
    return result


def apply(expected_digest, cutoff=None, audit_path=None, domains=None):
    require_admin()
    from saeenaria_portal.work_settings import paused

    if not paused():
        frappe.throw("پیش از پاکسازی، تولید خودکار را متوقف کنید")
    actual = plan(cutoff, domains)
    if actual["digest"] != expected_digest:
        frappe.throw("فهرست پاکسازی تغییر کرده است؛ پیش‌نمایش تازه لازم است")
    if not audit_path:
        frappe.throw("مسیر ثبت گزارش خصوصی پاکسازی لازم است")
    path = Path(frappe.get_site_path("private", "readiness-cleanup", Path(audit_path).name))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        frappe.throw("گزارش پاکسازی قبلاً وجود دارد")
    path.write_text(json.dumps(actual, ensure_ascii=False, indent=2), encoding="utf-8")
    path.chmod(0o600)
    # Remove dependent review records before their sources; no dangling Data links.
    order = {
        "Portal Report": 0,
        "Portal Record": 1,
        "Portal Metric Value": 2,
        "Portal Action": 3,
        "Portal Inventory Snapshot": 4,
    }
    for row in sorted(actual["delete"], key=lambda row: order[row["doctype"]]):
        for review in frappe.get_all(
            "Portal Activity Review",
            filters={"source_type": row["doctype"], "source_name": row["name"]},
            pluck="name",
        ):
            frappe.delete_doc(
                "Portal Activity Review", review, ignore_permissions=True, delete_permanently=True
            )
        frappe.local.portal_readiness_delete = (row["doctype"], row["name"])
        try:
            frappe.delete_doc(
                row["doctype"], row["name"], ignore_permissions=True, delete_permanently=True
            )
        finally:
            frappe.local.portal_readiness_delete = None
    from saeenaria_portal.reviews import save_review

    for row in actual["waive"]:
        doc = frappe.get_doc("Portal Activity Review", row["name"])
        doc.status = "Not Required"
        doc.review_note = "خروج از الزام تأیید برای دوره پیش از تحویل، طبق تصمیم مدیریت"
        doc.reviewed_at = None
        doc.reviewed_by = None
        # Explicit source requirement is reset for this one-time prelaunch waiver.
        if doc.source_type in (
            "Portal Action",
            "Portal Record",
            "Portal Metric Value",
            "Portal Report",
        ) and frappe.db.exists(doc.source_type, doc.source_name):
            frappe.db.set_value(
                doc.source_type,
                doc.source_name,
                {"require_manager_review": 0, "review_requested": 0},
                update_modified=False,
            )
        save_review(doc)
        doc.add_comment(
            "Info",
            "ثبت وضعیت بی‌نیاز از تأیید در پاکسازی پیش از تحویل؛ تأیید مدیریتی یا تکمیل کار ثبت نشد",
        )
    for row in actual["cache_files"]:
        cache = Path(frappe.get_site_path("private", "purchase_reports", row["name"]))

        def remove_cache(path=cache, expected=row["sha256"]):
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
                path.unlink()

        frappe.db.after_commit.add(remove_cache)
    return {
        "counts": actual["counts"],
        "protected": len(actual["protected"]),
        "digest": expected_digest,
        "audit": str(path),
    }
