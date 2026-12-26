"""Inspect metric definitions and effective permissions without saving documents."""
import json
from collections import Counter
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    metrics = frappe.db.sql("SELECT * FROM `tabPortal Metric` ORDER BY name", as_dict=True)
    users = frappe.db.sql("SELECT name,user_type FROM tabUser WHERE enabled=1 ORDER BY name", as_dict=True)
    matrix = []
    for user in users:
        frappe.set_user(user.name)
        relevant = sorted(set(frappe.get_roles()) & {"System Manager", "Portal Administrator", "Company Director", "Domain Officer", "Portal Contributor", "Portal HR Manager"})
        list_denied = False
        try:
            visible = frappe.get_list("Portal Metric", fields=["name", "domain"], limit_page_length=0)
        except frappe.PermissionError:
            visible = []
            list_denied = True
        matrix.append(dict(account=user.name if user.name in ("Administrator", "Guest") else "existing user",
            user_type=user.user_type, roles=relevant, visible_count=len(visible), list_denied=list_denied,
            visible_domains=sorted({r.domain for r in visible}),
            create=bool(frappe.has_permission("Portal Metric", ptype="create")),
            writable=sum(bool(frappe.has_permission("Portal Metric", ptype="write", doc=frappe.get_doc("Portal Metric", r.name))) for r in visible)))
    frappe.set_user("Administrator")
    meta = frappe.get_meta("Portal Metric")
    result = dict(site=frappe.local.site, version=frappe.__version__, count=len(metrics),
        frequencies=dict(Counter(m.frequency for m in metrics)),
        target_configured=sum(bool(m.has_default_target) for m in metrics),
        thresholds_configured=sum(bool(m.thresholds_configured) for m in metrics),
        missing_owner=sum(not bool(m.data_owner) for m in metrics),
        missing_formula=sum(not bool(m.formula) for m in metrics),
        missing_source=sum(not bool(m.source) for m in metrics),
        target_numbers_without_flag=sum(bool(m.default_target) and not m.has_default_target for m in metrics),
        threshold_numbers_without_flag=sum(bool(m.green_threshold or m.red_threshold) and not m.thresholds_configured for m in metrics),
        custom_fields=frappe.db.sql("SELECT fieldname FROM `tabCustom Field` WHERE dt='Portal Metric'", as_dict=True),
        property_setters=frappe.db.sql("SELECT field_name,property,value FROM `tabProperty Setter` WHERE doc_type='Portal Metric'", as_dict=True),
        version_count=frappe.db.sql("SELECT COUNT(*) FROM tabVersion WHERE ref_doctype='Portal Metric'")[0][0],
        fields=[dict(name=d.fieldname,type=d.fieldtype,depends_on=d.depends_on,description=d.description,in_list_view=d.in_list_view) for d in meta.fields],
        permissions=matrix)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
finally:
    frappe.db.rollback()
    frappe.destroy()
