"""Snapshot/compare business rows and field semantics around local DocType reload."""
import json
import sys
from pathlib import Path
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    meta = frappe.get_meta("Portal Metric")
    result = {"rows": {}, "semantics": {}}
    for table in ("Portal Metric", "Portal Metric Value", "Portal Activity Review", "Portal Assignment", "Has Role"):
        result["rows"][table] = frappe.db.sql(f"SELECT * FROM `tab{table}` ORDER BY name", as_dict=True)
    result["permissions"] = frappe.db.sql("SELECT * FROM tabDocPerm WHERE parent='Portal Metric' ORDER BY name", as_dict=True)
    for df in meta.fields:
        if df.fieldtype in ("Section Break", "Column Break"):
            continue
        result["semantics"][df.fieldname] = {k:df.get(k) for k in (
            "fieldtype", "options", "default", "reqd", "read_only", "hidden", "permlevel", "unique", "precision", "length")}
    payload = json.loads(json.dumps(result, default=str))
    path = Path("/tmp/portal-metric-presentation-before.json")
    if sys.argv[1] == "before":
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        print("Saved local pre-change snapshot; no database writes")
    else:
        baseline = json.loads(path.read_text(encoding="utf-8"))
        # reload-doc recreates DocPerm child rows with new names/timestamps.
        # Compare every permission attribute, excluding only those row identities.
        for state in (baseline, payload):
            state["permissions"] = sorted(
                [{k:v for k,v in row.items() if k not in ("name", "creation", "modified")} for row in state["permissions"]],
                key=lambda row:(row["role"], row["permlevel"]))
        if payload != baseline:
            for key in payload:
                if payload[key] != baseline[key]:
                    print("Changed group:", key)
                    if key == "semantics":
                        print({name: (baseline[key].get(name), payload[key].get(name)) for name in set(payload[key]) | set(baseline[key]) if baseline[key].get(name) != payload[key].get(name)})
                    elif key == "permissions":
                        print("Before:", baseline[key])
                        print("After:", payload[key])
            raise AssertionError("Business rows, permissions or field semantics changed")
        print("PASS: all metric/value/review/assignment/role rows, permissions and field semantics unchanged")
        print("Translations:", {word:frappe._(word, lang="fa") for word in ("Higher", "Lower", "Daily", "Weekly", "Monthly", "Quarterly")})
finally:
    frappe.db.rollback()
    frappe.destroy()
