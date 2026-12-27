"""Preservation guard: allow only the independently planned prelaunch cleanup."""

import hashlib
import json
import os
import sys
from pathlib import Path

import frappe

bench = Path(sys.prefix).parent
os.chdir(bench / "sites")
frappe.init(site=os.environ["PORTAL_SITE"], sites_path=str(bench / "sites"))
frappe.connect()
frappe.set_user("Administrator")
plan = json.loads(Path(os.environ["READINESS_PLAN"]).read_text())
release = os.environ["RELEASE_ID"]
if not release.isalnum():
    raise ValueError("Invalid release")
deleted = {(row["doctype"], row["name"]) for row in plan["delete"]}
waived = {row["name"] for row in plan["waive"]}
review_rows = frappe.get_all(
    "Portal Activity Review", fields=["name", "source_type", "source_name"]
)
deleted_reviews = {row.name for row in review_rows if (row.source_type, row.source_name) in deleted}
# Keep review ids in the plan-specific baseline even after their deletion.
path = Path(frappe.get_site_path("private", "release-verification", release + ".json"))
if sys.argv[1] != "before":
    deleted_reviews = set(json.loads(path.read_text())["deleted_reviews"])
references = deleted | {("Portal Activity Review", name) for name in deleted_reviews}
policy_tables = {
    "Portal Action",
    "Portal Template",
    "Portal Record",
    "Portal Metric",
    "Portal Metric Value",
    "Portal Report",
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, default=str, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def snapshot():
    result = {}
    tables = frappe.db.sql(
        "SELECT name FROM tabDocType WHERE name LIKE 'Portal %' AND issingle=0 ORDER BY name",
        pluck=True,
    )
    tables += [
        "File",
        "User",
        "Has Role",
        "User Permission",
        "Custom DocPerm",
        "Custom Field",
        "Property Setter",
        "DocShare",
        "Comment",
        "Version",
        "ToDo",
        "Deleted Document",
    ]
    for table in tables:
        output = {}
        for row in frappe.db.sql(f"SELECT * FROM `tab{table}` ORDER BY name", as_dict=True):
            name = row["name"]
            if (table, name) in deleted or (
                table == "Portal Activity Review" and name in deleted_reviews
            ):
                continue
            reference = (
                row.get("reference_doctype")
                or row.get("ref_doctype")
                or row.get("share_doctype")
                or "",
                row.get("reference_name") or row.get("docname") or row.get("share_name") or "",
            )
            if reference in references:
                continue
            if table in policy_tables:
                row["require_manager_review"] = int(row.get("require_manager_review") or 0)
                if table not in ("Portal Template", "Portal Metric"):
                    row["review_requested"] = int(row.get("review_requested") or 0)
            if table == "Portal Activity Review" and name in waived:
                row.update(
                    status="Not Required",
                    review_note="خروج از الزام تأیید برای دوره پیش از تحویل، طبق تصمیم مدیریت",
                    reviewed_by=None,
                    reviewed_at=None,
                )
                row.pop("modified", None)
                row.pop("modified_by", None)
            output[name] = digest(row)
        result[table] = output
    permissions = frappe.db.sql(
        "SELECT * FROM tabDocPerm WHERE parent!='Portal Work Settings'", as_dict=True
    )
    for row in permissions:
        for key in ("name", "creation", "modified"):
            row.pop(key, None)
    result["DocPerm semantics"] = digest(sorted(permissions, key=digest))
    result["Single settings"] = digest(
        frappe.db.sql(
            "SELECT * FROM tabSingles WHERE doctype!='Portal Work Settings' ORDER BY doctype,field",
            as_dict=True,
        )
    )
    for name in (
        "site_config.json",
        "../common_site_config.json",
        "private/purchase-order-connections.json",
    ):
        config_path = Path(frappe.get_site_path(name))
        if config_path.exists():
            data = json.loads(config_path.read_text())
            if name == "site_config.json":
                data.pop("maintenance_mode", None)
            result["Config:" + name] = digest(data)
    ignored = {row["name"] for row in plan.get("cache_files", [])}
    files = {}
    for folder in ("public/files", "private/files", "private/purchase_reports"):
        root = Path(frappe.get_site_path(folder))
        if not root.exists():
            continue
        for file in root.rglob("*"):
            if not file.is_file() or file.name.endswith(".lock") or file.name in ignored:
                continue
            h = hashlib.sha256()
            with file.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
            files[str(file.relative_to(Path(frappe.get_site_path())))] = h.hexdigest()
    result["Attachments and source files"] = files
    return result


try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    actual = snapshot()
    if sys.argv[1] == "before":
        if path.exists():
            raise RuntimeError("Baseline exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "state": actual,
                    "deleted_reviews": sorted(deleted_reviews),
                    "digest": plan["digest"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        path.chmod(0o600)
        print(json.dumps({"groups": len(actual), "baseline": str(path)}))
    else:
        expected = json.loads(path.read_text())["state"]
        seen_deletions = set()
        for table in ("Comment", "Version"):
            for name in set(actual[table]) - set(expected[table]):
                row = frappe.db.get_value(
                    table,
                    name,
                    [
                        "reference_doctype",
                        "reference_name",
                        "comment_type",
                        "content",
                        "subject",
                        "owner",
                        "comment_email",
                    ]
                    if table == "Comment"
                    else ["ref_doctype", "docname", "data"],
                    as_dict=True,
                )
                if table == "Comment":
                    if row.comment_type == "Deleted":
                        reference = (row.reference_doctype, (row.subject or "").rsplit(" ", 1)[-1])
                        assert reference in references and reference not in seen_deletions, (
                            reference
                        )
                        assert not row.reference_name and not row.content
                        assert row.owner == "Administrator" and row.comment_email == "Administrator"
                        seen_deletions.add(reference)
                    else:
                        assert (
                            row.reference_doctype == "Portal Activity Review"
                            and row.reference_name in waived
                            and row.comment_type == "Info"
                            and "ثبت وضعیت بی‌نیاز از تأیید در پاکسازی پیش از تحویل"
                            in (row.content or "")
                        )
                else:
                    assert (
                        row.ref_doctype == "Portal Activity Review"
                        and row.docname in waived
                        and "Not Required" in row.data
                    )
                actual[table].pop(name)
        assert seen_deletions == references, "Deletion audit does not match the plan"
        changed = [
            key for key in set(expected) | set(actual) if expected.get(key) != actual.get(key)
        ]
        assert not changed, "Unexpected changes: " + ",".join(changed)
        for dt, name in deleted:
            assert not frappe.db.exists(dt, name), (dt, name)
        for name in waived:
            row = frappe.db.get_value(
                "Portal Activity Review",
                name,
                ["status", "reviewed_by", "reviewed_at"],
                as_dict=True,
            )
            assert (
                row and row.status == "Not Required" and not row.reviewed_by and not row.reviewed_at
            ), name
        assert not frappe.db.exists(
            "Portal Activity Review", {"status": ["in", ["Pending", "Returned"]]}
        ), "Queue not empty"
        from saeenaria_portal.work_settings import paused

        assert paused()
        from saeenaria_portal.services.actions import dashboard

        result = dashboard()
        assert result["mine"] is True and all(
            row.responsible == frappe.session.user for row in result["actions"]
        )
        print(
            json.dumps(
                {
                    "result": "PASS",
                    "preserved_groups": len(actual),
                    "planned_deletions": len(deleted),
                    "waived_reviews": len(waived),
                    "queue_empty": True,
                    "generation_paused": True,
                    "default_mine": True,
                }
            )
        )
finally:
    frappe.db.rollback()
    frappe.destroy()
