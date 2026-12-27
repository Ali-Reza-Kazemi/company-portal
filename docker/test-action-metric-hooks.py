"""Exercise installed Frappe document hooks; all fixture writes are rolled back."""
import frappe
from test_support import init_site

init_site()
from saeenaria_portal.testing import portal_fixtures

try:
    with portal_fixtures() as f:
        metric = frappe.get_doc(dict(
            doctype="Portal Metric", require_manager_review=1, domain=f.domains[0], title="Hook regression",
            definition="Disposable regression fixture", unit="count",
            direction="Higher", frequency="Monthly",
        )).insert()
        action = frappe.get_doc(dict(
            doctype="Portal Action", review_requested=1, domain=f.domains[0], responsible=f.employee,
            title="Hook regression", due_date="2099-01-15", metric=metric.name,
            status="Open", progress=0, is_demo=1,
        )).insert()
        assert not frappe.db.exists("Portal Metric Value", {"metric": metric.name})
        frappe.set_user(f.employee)
        action.update(dict(status="Completed", progress=100, result="Done", metric_actual=7))
        action.save()
        values = frappe.get_all("Portal Metric Value", filters={"metric": metric.name}, fields=["*"])
        assert len(values) == 1, "Completion hook must create exactly one metric value"
        value = values[0]
        assert value.actual == 7 and value.responsible == f.employee
        assert value.source == "فعالیت مستقیم: " + action.name
        action.reload()
        assert str(action.metric_period_start) == str(value.period_start)
        assert str(action.metric_period_end) == str(value.period_end)
        for doctype, name in (("Portal Action", action.name), ("Portal Metric Value", value.name)):
            assert frappe.db.exists("Portal Activity Review", {"source_key": doctype + ":" + name})
        action.metric_actual = 9
        action.save()
        action.reload()
        action.save()
        values = frappe.get_all("Portal Metric Value", filters={"metric": metric.name}, fields=["name", "actual"])
        assert len(values) == 1 and values[0].name == value.name and values[0].actual == 9
        assert getattr(frappe.local, "portal_action_metric_sync", None) is None
        forbidden = frappe.get_doc("Portal Metric Value", value.name)
        forbidden.responsible = f.manager
        try:
            forbidden.save()
            raise AssertionError("Employee must not change metric responsibility directly")
        except frappe.PermissionError:
            pass
        plain = frappe.get_doc(dict(
            doctype="Portal Action", review_requested=1, domain=f.domains[0], responsible=f.employee,
            title="No metric", due_date="2099-01-15", status="Completed",
            progress=100, result="Done", is_demo=1,
        )).insert()
        assert frappe.db.exists("Portal Activity Review", {"source_key": "Portal Action:" + plain.name})
    assert not frappe.db.exists("Portal Metric", metric.name), "Fixtures must be rolled back"
    print("PASS: completion creates metric and both reviews; edits update without duplicates; plain action unchanged; fixtures rolled back")
finally:
    frappe.db.rollback()
    frappe.destroy()
