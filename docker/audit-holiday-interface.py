"""Read-only holiday metadata and permission audit; never invokes sync or save."""
import json
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    from saeenaria_portal.permissions import admin, roles

    users = frappe.db.sql("SELECT name,user_type FROM tabUser WHERE enabled=1 ORDER BY name", as_dict=True)
    sample = frappe.get_doc("Portal Holiday", frappe.db.sql("SELECT name FROM `tabPortal Holiday` ORDER BY date LIMIT 1")[0][0])
    matrix = []
    for user in users:
        frappe.set_user(user.name)
        relevant = sorted(roles(user.name) & {"System Manager", "Portal Administrator", "Company Director", "Domain Officer", "Portal Contributor", "Portal HR Manager"})
        allowed_sync = user.name != "Guest" and (admin(user.name) or "Company Director" in roles(user.name))
        matrix.append(dict(account="Administrator" if user.name == "Administrator" else "Guest" if user.name == "Guest" else "existing user",
            user_type=user.user_type, roles=relevant, sync_page_and_endpoint=allowed_sync,
            permissions={p:bool(frappe.has_permission("Portal Holiday", ptype=p, doc=sample if p != "create" else None))
                         for p in ("read", "create", "write", "delete", "export")},
            calendar_sync_read=bool(frappe.has_permission("Portal Calendar Sync", ptype="read"))))
    frappe.set_user("Administrator")
    holidays = frappe.db.sql("SELECT date,title,enabled,source_url,source_year,imported_title FROM `tabPortal Holiday` ORDER BY date", as_dict=True)
    print(json.dumps(dict(site=frappe.local.site, version=frappe.__version__, permissions=matrix,
        holiday_count=len(holidays), enabled=sum(bool(h.enabled) for h in holidays),
        manual_or_edited=sum(h.source_url != "https://www.time.ir/event-year" or h.title != h.imported_title for h in holidays),
        sync_status=frappe.db.sql("SELECT field,value FROM tabSingles WHERE doctype='Portal Calendar Sync' AND field IN ('last_year','last_sync','holiday_count')", as_dict=True),
        sync_scheduler=frappe.get_hooks("scheduler_events").get("daily"),
        holiday_permissions=[dict(role=p.role, read=p.read, write=p.write, create=p.create, delete=p.delete) for p in frappe.get_meta("Portal Holiday").permissions],
        date_field=dict(fieldtype=frappe.get_meta("Portal Holiday").get_field("date").fieldtype,
                        hidden=frappe.get_meta("Portal Holiday").get_field("date").hidden,
                        autoname=frappe.get_meta("Portal Holiday").autoname)), ensure_ascii=False, default=str, indent=2))
finally:
    frappe.db.rollback()
    frappe.destroy()
