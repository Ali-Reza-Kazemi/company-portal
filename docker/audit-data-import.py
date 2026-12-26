"""Read-only comparison of CSV prerequisites and standard Data Import access."""
import json
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    targets = ("Portal Action", "Portal Metric Value", "Portal Record")
    metadata = {dt:dict(allow_import=frappe.get_meta(dt).allow_import,
        import_role_rows=[dict(role=p.role, create=p.create, write=p.write, import_allowed=p.get("import")) for p in frappe.get_meta(dt).permissions],
        existing_count=frappe.db.sql(f"SELECT COUNT(*) FROM `tab{dt}`")[0][0]) for dt in targets}
    matrix = []
    for user in frappe.db.sql("SELECT name,user_type FROM tabUser WHERE enabled=1 ORDER BY name",as_dict=True):
        frappe.set_user(user.name)
        entry = dict(account=user.name if user.name in ("Administrator","Guest") else "existing user",
            user_type=user.user_type,
            roles=sorted(set(frappe.get_roles()) & {"Company Director","Domain Officer","Portal Contributor","Portal HR Manager"}),
            data_import_read=bool(frappe.has_permission("Data Import","read")),
            data_import_create=bool(frappe.has_permission("Data Import","create")),
            targets={dt:dict(create=bool(frappe.has_permission(dt,"create")),import_allowed=bool(frappe.has_permission(dt,"import"))) for dt in targets})
        matrix.append(entry)
    frappe.set_user("Administrator")
    rejected = {}
    for dt in targets:
        doc = frappe.get_doc(dict(doctype="Data Import", reference_doctype=dt, import_type="Insert New Records"))
        try:
            doc.validate_doctype()
            rejected[dt] = "allowed"
        except (frappe.ValidationError,frappe.PermissionError) as error:
            rejected[dt] = str(error)
    print(json.dumps(dict(site=frappe.local.site,version=frappe.__version__,metadata=metadata,users=matrix,
        unsaved_standard_validation=rejected,
        import_jobs=frappe.db.sql("SELECT COUNT(*) FROM `tabData Import`")[0][0],
        import_logs=frappe.db.sql("SELECT COUNT(*) FROM `tabData Import Log`")[0][0]),ensure_ascii=False,default=str,indent=2))
finally:
    frappe.db.rollback()
    frappe.destroy()
