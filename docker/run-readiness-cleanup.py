"""Operator-only preview/apply; plan paths stay in the selected site's private area."""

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
release = os.environ["RELEASE_ID"]
if not release.isalnum():
    raise ValueError("Invalid release")
path = Path(frappe.get_site_path("private", "readiness-cleanup", release + "-plan.json"))
try:
    from saeenaria_portal import readiness_cleanup

    if sys.argv[1] == "preview":
        plan = readiness_cleanup.plan()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise RuntimeError("Plan already exists")
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        path.chmod(0o600)
        print(
            json.dumps(
                {
                    "site": frappe.local.site,
                    "counts": plan["counts"],
                    "protected": len(plan["protected"]),
                    "digest": plan["digest"],
                    "plan": str(path),
                }
            )
        )
    elif sys.argv[1] == "apply":
        plan = json.loads(path.read_text())
        assert plan["site"] == frappe.local.site, "Wrong site plan"
        frappe.db.set_single_value(
            "Portal Work Settings", {"pause_automatic_work": 1, "work_start_date": plan["cutoff"]}
        )
        result = readiness_cleanup.apply(
            plan["digest"], cutoff=plan["cutoff"], audit_path=release + "-applied.json"
        )
        frappe.db.commit()
        print(json.dumps(result))
    else:
        raise ValueError("Use preview or apply")
finally:
    frappe.db.rollback()
    frappe.destroy()
