"""Read-only production preservation guard for task fixes; no fixtures or writes."""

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


def digest(value):
    raw = json.dumps(value, default=str, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def fingerprint(rows):
    return {"count": len(rows), "sha256": digest(rows)}


def state():
    result = {}
    tables = frappe.db.sql(
        "SELECT name FROM tabDocType WHERE name LIKE 'Portal %' AND issingle=0 ORDER BY name",
        pluck=True,
    )
    for table in tables + [
        "File",
        "Custom DocPerm",
        "Custom Field",
        "Property Setter",
        "User Permission",
        "DocShare",
        "Has Role",
        "User",
        "System Settings",
    ]:
        if table == "System Settings":
            continue
        rows = frappe.db.sql(f"SELECT * FROM `tab{table}` ORDER BY name", as_dict=True)
        if table == "Portal Template":
            for row in rows:
                row["preparation_days"] = int(row.get("preparation_days") or 0)
        result[table] = fingerprint(rows)
    result["All single settings"] = fingerprint(
        frappe.db.sql("SELECT * FROM tabSingles ORDER BY doctype,field", as_dict=True)
    )
    permissions = frappe.db.sql("SELECT * FROM tabDocPerm", as_dict=True)
    for row in permissions:
        for field in ("name", "creation", "modified"):
            row.pop(field, None)
    result["DocPerm semantics"] = fingerprint(sorted(permissions, key=digest))
    meta = frappe.get_meta("Portal Template")
    result["Template existing field semantics"] = {
        f.fieldname: {
            key: f.get(key)
            for key in (
                "fieldtype",
                "options",
                "default",
                "reqd",
                "read_only",
                "hidden",
                "permlevel",
                "unique",
                "precision",
                "length",
            )
        }
        for f in meta.fields
        if f.fieldname != "preparation_days"
        and f.fieldtype not in ("Section Break", "Column Break")
    }
    for name in (
        "site_config.json",
        "../common_site_config.json",
        "private/purchase-order-connections.json",
    ):
        path = Path(frappe.get_site_path(name))
        if path.exists():
            config = json.loads(path.read_text())
            if name == "site_config.json":
                config.pop("maintenance_mode", None)
            result["Config:" + name] = digest(config)
    blobs = []
    for url in frappe.get_all("File", filters={"is_folder": 0}, pluck="file_url"):
        if url and url.startswith(("/files/", "/private/files/")):
            path = Path(
                frappe.get_site_path(
                    "public" + url if url.startswith("/files/") else url.lstrip("/")
                )
            )
            if not path.exists():
                blobs.append((url, "missing"))
            else:
                h = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        h.update(block)
                blobs.append((url, h.hexdigest()))
    result["Attachment blobs"] = fingerprint(sorted(blobs))
    return result


try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    release = os.environ["RELEASE_ID"]
    if not release.isalnum():
        raise ValueError("Invalid release identifier")
    path = Path(frappe.get_site_path("private", "release-verification", release + ".json"))
    actual = state()
    if sys.argv[1] == "before":
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise RuntimeError("Refusing to overwrite baseline")
        path.write_text(json.dumps(actual, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        path.chmod(0o600)
        print(json.dumps({"baseline": str(path), "groups": len(actual)}))
    else:
        expected = json.loads(path.read_text())
        actual = json.loads(json.dumps(actual, default=str))
        changed = [
            key for key in set(expected) | set(actual) if expected.get(key) != actual.get(key)
        ]
        assert not changed, "Changed preservation groups: " + ", ".join(changed)
        assert frappe.get_meta("Portal Template").has_field("preparation_days")
        from frappe.model.base_document import get_controller
        from saeenaria_portal.attachments import ActionEvidenceMixin
        from saeenaria_portal.services.actions import dashboard

        assert issubclass(get_controller("File"), ActionEvidenceMixin)
        data = dashboard(mine=0)
        assert "responsibles" in data
        if data["responsibles"]:
            person = data["responsibles"][0]["name"]
            assert all(
                row.responsible == person
                for row in dashboard(mine=0, responsible=person)["actions"]
            )
        print(
            json.dumps(
                {
                    "result": "PASS",
                    "unchanged_groups": len(actual),
                    "actions": len(data["actions"]),
                    "file_guard": True,
                    "person_filter": True,
                }
            )
        )
finally:
    frappe.db.rollback()
    frappe.destroy()
