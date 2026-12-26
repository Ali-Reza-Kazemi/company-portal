"""Read-only integration checks through the standard Script Report runner."""
import json
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    from frappe.desk.query_report import run
    from saeenaria_portal.services.actions import dashboard, timing_status
    from saeenaria_portal.saeenaria_portal.report.portal_action_management.portal_action_management import execute, REVIEW, TIMING

    def snapshot():
        return {table:frappe.db.sql(f"SELECT * FROM `tab{table}` ORDER BY name", as_dict=True)
                for table in ("Portal Action", "Portal Metric", "Portal Metric Value", "Portal Activity Review", "Portal Assignment", "DocPerm", "Custom DocPerm", "User")}

    before = snapshot()
    user_roles = frappe.db.sql("SELECT * FROM `tabHas Role` WHERE parenttype='User' ORDER BY name", as_dict=True)
    report_count = frappe.db.sql("SELECT COUNT(*) FROM tabReport")[0][0]
    owner = frappe.db.sql("SELECT responsible FROM `tabPortal Action` WHERE domain='inventory' LIMIT 1")[0][0]
    for filters in ({}, {"domain":"inventory"}, {"responsible":owner}, {"domain":"inventory", "responsible":owner}, {"from_date":"2026-12-15", "to_date":"2026-12-22", "responsible":owner}, {"is_demo":1}):
        expected = dashboard(domain=filters.get("domain"), start=filters.get("from_date"), end=filters.get("to_date"), is_demo=filters.get("is_demo",0), mine=0)["actions"]
        # Independently filter the original cart output for this small fixture set.
        if filters.get("responsible"):
            expected = [r for r in expected if r.responsible == filters["responsible"]]
        actual = run("Portal Action Management", filters=filters)
        data = actual["result"]
        assert {r["action"] for r in data} == {r.name for r in expected}
        by_name = {r.name:r for r in expected}
        for row in data:
            source = by_name[row["action"]]
            assert row["review_status"] == REVIEW.get(source.review_status, "بررسی ثبت نشده")
            assert row["timing_status"] == TIMING[source.timing_status]
            assert row["progress"] == source.progress
        assert actual["report_summary"][0]["value"] == len(expected)
    try:
        run("Portal Action Management", filters={"from_date":"2026-12-22", "to_date":"2026-12-15"})
        raise AssertionError("Invalid date range accepted")
    except frappe.ValidationError:
        pass
    base = frappe._dict(status="Completed", completed_at="2026-10-20 10:00:00", completion_due_date="2026-10-19", due_date="2026-10-25")
    assert timing_status(base) == "Late"
    base.completed_at = None
    assert timing_status(base) == "Unknown"
    denied = 0
    for user in frappe.db.sql("SELECT name FROM tabUser WHERE enabled=1 AND name<>'Administrator'", pluck=True):
        frappe.set_user(user)
        # Existing users have no report permission; do not grant it for this demo.
        assert not frappe.has_permission("Portal Action", "report")
        for call in (lambda:run("Portal Action Management", filters={}), lambda:execute({})):
            try:
                call()
                raise AssertionError("Unauthorized report execution accepted")
            except frappe.PermissionError:
                pass
        denied += 1
    frappe.set_user("Administrator")
    assert before == snapshot(), "Business data or permissions changed"
    assert user_roles == frappe.db.sql("SELECT * FROM `tabHas Role` WHERE parenttype='User' ORDER BY name", as_dict=True)
    assert report_count == frappe.db.sql("SELECT COUNT(*) FROM tabReport")[0][0]
    print(json.dumps(dict(result="PASS", checks="standard runner, portal parity, review/timing columns, domain/date/demo filters, invalid range, late/unknown timing, denied direct/runner access, no data/permission/role changes", denied_users=denied), ensure_ascii=False))
finally:
    frappe.db.rollback()
    frappe.destroy()
