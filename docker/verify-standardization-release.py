"""Read-only production checks around the narrowly scoped metadata reload.

Run with the bench Python. PORTAL_SITE and RELEASE_ID are required. The baseline
contains hashes/counts, never operational row content or connection secrets.
"""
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


def fingerprint(rows):
    raw = json.dumps(rows, default=str, sort_keys=True, ensure_ascii=False).encode()
    return {"count": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}


def state():
    result = {}
    tables = frappe.db.sql(
        "SELECT name FROM tabDocType WHERE name LIKE 'Portal %' AND issingle=0 ORDER BY name",
        pluck=True,
    )
    for table in tables + ["Custom DocPerm", "User Permission", "DocShare"]:
        result[table] = fingerprint(frappe.db.sql(f"SELECT * FROM `tab{table}` ORDER BY name", as_dict=True))
    result["User access/language"] = fingerprint(frappe.db.sql(
        "SELECT name,enabled,user_type,language FROM tabUser ORDER BY name", as_dict=True))
    result["Has Role"] = fingerprint(frappe.db.sql(
        "SELECT * FROM `tabHas Role` WHERE NOT (parenttype='Report' AND parent='Portal Action Management') ORDER BY name",
        as_dict=True))
    permissions = frappe.db.sql("SELECT * FROM tabDocPerm", as_dict=True)
    for row in permissions:
        for field in ("name", "creation", "modified"):
            row.pop(field, None)
    permissions.sort(key=lambda row: json.dumps(row, default=str, sort_keys=True))
    result["DocPerm semantics"] = fingerprint(permissions)
    result["Portal single settings"] = fingerprint(frappe.db.sql(
        "SELECT * FROM tabSingles WHERE doctype LIKE 'Portal %' ORDER BY doctype,field", as_dict=True))
    meta = frappe.get_meta("Portal Metric")
    result["Metric field semantics"] = {
        field.fieldname: {key: field.get(key) for key in (
            "fieldtype", "options", "default", "reqd", "read_only", "hidden", "permlevel", "unique", "precision", "length")}
        for field in meta.fields if field.fieldtype not in ("Section Break", "Column Break")
    }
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
            raise RuntimeError("Refusing to overwrite release baseline")
        path.write_text(json.dumps(actual, ensure_ascii=False, default=str, sort_keys=True), encoding="utf-8")
        path.chmod(0o600)
        print(json.dumps({"baseline": str(path), "groups": len(actual)}))
    else:
        expected = json.loads(path.read_text(encoding="utf-8"))
        actual = json.loads(json.dumps(actual, default=str))
        changed = [key for key in set(expected) | set(actual) if expected.get(key) != actual.get(key)]
        assert not changed, "Changed data/permission groups: " + ", ".join(changed)
        from saeenaria_portal.imports import import_catalog
        from saeenaria_portal.import_schema import guide_html, template_csv
        from saeenaria_portal.services.actions import dashboard
        from saeenaria_portal.saeenaria_portal.report.portal_action_management.portal_action_management import execute

        schemas = import_catalog()["schemas"]
        assert len(schemas) == 3
        for schema in schemas:
            assert template_csv(schema).startswith(b"\xef\xbb\xbf")
            assert "راهنمای ورود" in guide_html(schema).decode()
        columns, rows, *_ = execute({})
        assert {row["action"] for row in rows} == {row.name for row in dashboard(mine=0)["actions"]}
        assert {"review_status", "timing_status"} <= {column["fieldname"] for column in columns}
        handlers = frappe.get_hooks("doc_events")["Portal Action"]["on_update"]
        assert "saeenaria_portal.reviews.sync" in handlers
        assert "saeenaria_portal.metrics.sync_action_metric" in handlers
        print(json.dumps({"result": "PASS", "unchanged_groups": len(actual), "report_rows": len(rows), "csv_types": 3, "both_action_hooks": True}))
finally:
    frappe.db.rollback()
    frappe.destroy()
