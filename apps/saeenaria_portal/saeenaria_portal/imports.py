"""Two-phase CSV import. Validation and insertion share the same document rules."""
import csv
import io
from itertools import islice
import frappe
from frappe.utils import cint, flt
from saeenaria_portal.permissions import admin, roles
from saeenaria_portal.import_schema import FIELDS, MAX_ROWS, MAX_BYTES, catalog, schema_for, template_csv, guide_html

def signed_in():
    if frappe.session.user == "Guest":
        frappe.throw("برای دریافت قالب و راهنما وارد حساب کاربری شوید", frappe.PermissionError)


@frappe.whitelist()
def import_catalog():
    signed_in()
    return {"schemas": catalog(), "max_rows": MAX_ROWS, "max_bytes": MAX_BYTES}


@frappe.whitelist()
def download_import_help(doctype, kind="template"):
    signed_in()
    schema = schema_for(doctype)
    if kind not in ("template", "guide"):
        frappe.throw("نوع دریافت معتبر نیست")
    frappe.local.response.update(dict(type="download",
        filename="portal-" + schema["slug"] + ("-template.csv" if kind == "template" else "-guide.html"),
        filecontent=template_csv(schema) if kind == "template" else guide_html(schema),
        content_type="text/csv; charset=utf-8" if kind == "template" else "text/html; charset=utf-8"))


def readable_error(exc, doctype):
    if isinstance(exc, frappe.DuplicateEntryError):
        return "رکورد تکراری است؛ شناسه منبع یا ترکیب شاخص و دوره قبلاً ثبت شده است."
    if isinstance(exc, frappe.PermissionError):
        return "اجازه ثبت این سطر یا تعیین مسئول/هدف آن را ندارید؛ حوزه و سطح دسترسی را بررسی کنید."
    if isinstance(exc, frappe.LinkValidationError):
        return "یکی از شناسه‌های حوزه، کاربر یا شاخص پیدا نشد؛ شناسه فنی معتبر را وارد کنید."
    text = frappe.utils.strip_html(str(exc)).strip()
    if isinstance(exc, frappe.MandatoryError):
        labels = [df.label for df in frappe.get_meta(doctype).fields if df.reqd]
        return "یکی از فیلدهای الزامی خالی است؛ این ستون‌ها را بررسی کنید: " + "، ".join(labels)
    # Keep domain-specific Persian validation; never expose SQL or tracebacks in the UI.
    if any("\u0600" <= char <= "\u06ff" for char in text) and not any(token in text for token in ("Traceback", "INSERT INTO", "UPDATE `", "pymysql", "MySQLdb")):
        return text[:400]
    return "مقدار یکی از ستون‌ها معتبر نیست؛ نوع عدد، تاریخ میلادی و مقادیر مجاز گزینه‌ها را با راهنما تطبیق دهید."

@frappe.whitelist(methods=["POST"])
def import_csv(doctype, content, confirm=0):
    if doctype not in FIELDS:
        frappe.throw("نوع فایل پشتیبانی نمی‌شود")
    frappe.has_permission(doctype,"create",throw=True)
    if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_BYTES:
        frappe.throw("حداکثر حجم فایل یک مگابایت است")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if (not reader.fieldnames or set(reader.fieldnames) - FIELDS[doctype]
            or len(reader.fieldnames) != len(set(reader.fieldnames))):
        frappe.throw("نام ستون‌ها معتبر نیست؛ از قالب نمونه استفاده کنید")
    records = list(islice(reader, MAX_ROWS + 1))
    if not records or len(records) > MAX_ROWS:
        frappe.throw("فایل باید بین یک تا دویست سطر داشته باشد")
    errors, docs, seen = [], [], set()
    frappe.db.savepoint("csv_preview")
    try:
        for number, row in enumerate(records,2):
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("تعداد ستون‌های سطر با سرستون یکسان نیست")
                if doctype == "Portal Metric Value" and not (admin(frappe.session.user) or "Company Director" in roles(frappe.session.user)) and (cint(row.get("has_target")) or flt(row.get("target"))):
                    raise frappe.PermissionError("تعیین هدف در فایل فقط برای مدیریت مجاز است")
                if doctype == "Portal Metric Value" and row.get("data_status") != "Missing" and not row.get("actual", "").strip():
                    raise ValueError("برای داده معتبر یا موقت مقدار واقعی لازم است")
                if doctype == "Portal Action":
                    # File must provide a stable, source-generated identifier.
                    if not row.get("schedule_key", "").strip():
                        raise ValueError("ستون schedule_key با شناسه یکتای منبع الزامی است")
                    row["schedule_key"] = "csv:" + row["schedule_key"]
                doc = frappe.get_doc({"doctype":doctype, **{k:v for k,v in row.items() if v != ""}})
                doc.insert()
                key = doc.get("dedup_key") or doc.get("schedule_key")
                if key in seen:
                    raise ValueError("سطر تکراری در فایل")
                seen.add(key)
                docs.append({"doctype":doctype, **{k:v for k,v in row.items() if v != ""}})
            except Exception as exc:
                errors.append({"row":number,"error":str(exc)[:400],"message":readable_error(exc, doctype)})
    finally:
        frappe.db.rollback(save_point="csv_preview")
    if errors:
        return {"valid":False,"errors":errors,"created":0}
    if not int(confirm):
        return {"valid":True,"rows":len(records),"errors":[],"created":0,"preview":records[:10]}
    for values in docs:
        frappe.get_doc(values).insert()
    return {"valid":True,"rows":len(records),"created":len(docs),"errors":[]}
