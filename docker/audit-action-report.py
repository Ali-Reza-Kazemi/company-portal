"""Compare the standard report query with portal action scopes, read-only."""
import json
from collections import Counter
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    from frappe.desk import reportview
    from saeenaria_portal.services.actions import dashboard
    users = frappe.db.sql("SELECT name,user_type FROM tabUser WHERE enabled=1 ORDER BY name", as_dict=True)
    matrix = []
    for user in users:
        frappe.set_user(user.name)
        item = dict(account=user.name if user.name in ("Administrator", "Guest") else "existing user",
            user_type=user.user_type,
            roles=sorted(set(frappe.get_roles()) & {"Company Director", "Domain Officer", "Portal Contributor", "Portal HR Manager"}),
            read=bool(frappe.has_permission("Portal Action", "read")),
            report=bool(frappe.has_permission("Portal Action", "report")),
            export=bool(frappe.has_permission("Portal Action", "export")))
        try:
            frappe.local.form_dict = frappe._dict(doctype="Portal Action", fields=json.dumps(["name", "title", "domain", "responsible", "due_date", "status", "progress", "is_demo"]),
                filters=json.dumps({"is_demo":0}), order_by="due_date asc", start=0, page_length=500)
            standard = reportview.get()
            standard_rows = [dict(zip(standard["keys"], row)) for row in standard["values"]] if isinstance(standard,dict) else []
            default = dashboard(is_demo=0)
            all_allowed = dashboard(is_demo=0, mine=0)
            standard_ids = {row["name"] for row in standard_rows}
            portal_ids = {row.name for row in all_allowed["actions"]}
            item.update(standard_query_count=len(standard_rows), portal_default_count=len(default["actions"]),
                portal_default_mine=default["mine"], portal_all_allowed_count=len(portal_ids),
                standard_only=sorted(standard_ids-portal_ids), portal_only=sorted(portal_ids-standard_ids),
                portal_timing=dict(Counter(row.timing_status for row in all_allowed["actions"])))
        except frappe.PermissionError:
            item["query_denied"] = True
        matrix.append(item)
    frappe.set_user("Administrator")
    print(json.dumps(dict(site=frappe.local.site, version=frappe.__version__, users=matrix,
        report_permission_rows=frappe.db.sql("SELECT role,`read`,report,`export` FROM tabDocPerm WHERE parent='Portal Action' ORDER BY idx", as_dict=True),
        saved_action_reports=frappe.db.sql("SELECT name,report_type FROM tabReport WHERE ref_doctype='Portal Action'", as_dict=True)),ensure_ascii=False,default=str,indent=2))
finally:
    frappe.db.rollback()
    frappe.destroy()
