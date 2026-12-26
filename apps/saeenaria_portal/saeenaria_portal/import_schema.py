"""Single source for allowed CSV columns, downloadable templates and field help."""
import csv
import io
from html import escape

import frappe

MAX_ROWS = 200
MAX_BYTES = 1_000_000
SCHEMAS = {
    "Portal Action": {
        "label": "اقدامات کاری", "slug": "actions",
        "note": "کلید برنامه، شناسه ثابت و یکتای منبع است؛ پیشوند csv: را سامانه اضافه می‌کند. تکرار فایل، رکورد قبلی را ویرایش نمی‌کند.",
        "fields": "title description domain metric metric_period_start metric_period_end metric_actual responsible priority start_date due_date status progress obstacle result is_demo schedule_key".split(),
    },
    "Portal Metric Value": {
        "label": "مقادیر دوره‌ای شاخص‌ها", "slug": "metric-values",
        "note": "ترکیب شاخص، شروع و پایان دوره و نوع داده باید یکتا باشد. برای داده معتبر یا موقت، مقدار واقعی لازم است. تعیین هدف فقط برای مدیریت مجاز است.",
        "fields": "domain metric period_start period_end data_status actual has_target target source source_updated_at is_demo".split(),
    },
    "Portal Record": {
        "label": "ورودی‌های عملیاتی", "slug": "records",
        "note": "شناسه منبع باید ثابت باشد. ترکیب حوزه، نوع ورودی، شناسه منبع و نوع داده یکتا است. قواعد قفل پیش‌بینی و تاریخ دوره همچنان اعمال می‌شوند.",
        "fields": "domain title record_type external_id record_date period_start period_end responsible status channel item_code customer_code service quantity amount cost planned_at ordered_at promised_at actual_at rating details baseline_snapshot is_demo".split(),
    },
}
FIELDS = {doctype: set(schema["fields"]) for doctype, schema in SCHEMAS.items()}
NOTES = {
    "domain": "شناسه حوزه را وارد کنید؛ عنوان نمایشی جای شناسه را نمی‌گیرد.",
    "responsible": "شناسه ورود کاربر مجاز را وارد کنید؛ نام نمایشی کافی نیست.",
    "metric": "شناسه شناسنامه شاخص در حوزه انتخاب‌شده.",
    "schedule_key": "شناسه یکتای منبع، بدون پیشوند csv:؛ برای اقدام الزامی است.",
    "external_id": "شناسه ثابت رویداد در منبع؛ در تکرار فایل تغییر نکند.",
    "is_demo": "۰ برای واقعی و ۱ برای آزمایشی؛ در فایل از ارقام انگلیسی 0 یا 1 استفاده کنید.",
    "actual": "برای Valid یا Provisional الزامی است؛ Missing با صفر تفاوت دارد.",
    "has_target": "0 یا 1؛ تعیین هدف فقط برای مدیریت مجاز است.",
    "target": "مقدار هدف؛ ثبت یا تغییر آن فقط برای مدیریت مجاز است.",
    "status": "برای تکمیل اقدام، progress برابر 100 و result غیرخالی لازم است.",
}


def catalog():
    result = []
    for doctype, schema in SCHEMAS.items():
        meta = frappe.get_meta(doctype)
        fields = []
        for name in schema["fields"]:
            df = meta.get_field(name)
            required = bool((df.reqd and df.default in (None, "")) or name == "schedule_key")
            note = NOTES.get(name, "")
            if name == "status" and doctype != "Portal Action":
                note = "وضعیت رویداد در منبع."
            if df.fieldtype in ("Date", "Datetime"):
                note = "تاریخ میلادی به شکل YYYY-MM-DD" + (" HH:MM:SS" if df.fieldtype == "Datetime" else "") + "؛ تاریخ شمسی فایل تبدیل نمی‌شود."
            options = [{"value": value, "label": frappe._(value, lang="fa")} for value in (df.options or "").splitlines()] if df.fieldtype == "Select" else []
            fields.append(dict(name=name, label=df.label or name, fieldtype=df.fieldtype,
                required=required, default=df.default, note=note, options=options,
                template=required or name in ("is_demo", "data_status", "actual")))
        result.append(dict(doctype=doctype, label=schema["label"], slug=schema["slug"], note=schema["note"], fields=fields))
    return result


def schema_for(doctype):
    if doctype not in SCHEMAS:
        frappe.throw("نوع فایل پشتیبانی نمی‌شود")
    return next(item for item in catalog() if item["doctype"] == doctype)


def template_csv(schema):
    stream = io.StringIO(newline="")
    csv.writer(stream).writerow([field["name"] for field in schema["fields"] if field["template"]])
    return ("\ufeff" + stream.getvalue()).encode("utf-8")


def guide_html(schema):
    rows = []
    for field in schema["fields"]:
        options = "؛ ".join(f'{option["value"]}: {option["label"]}' for option in field["options"])
        default = "" if field["default"] in (None, "") else "پیش‌فرض: " + str(field["default"])
        rows.append("<tr>" + "".join("<td>" + escape(str(value)) + "</td>" for value in (
            field["name"], field["label"], "الزامی" if field["required"] else "اختیاری / وابسته به شرایط",
            " · ".join(filter(None, (field["note"], default, options))))) + "</tr>")
    return ("<!doctype html><html lang='fa' dir='rtl'><meta charset='utf-8'><title>راهنمای CSV</title>"
        "<style>body{font:15px Tahoma,sans-serif;max-width:1100px;margin:32px auto;padding:0 20px;line-height:2;color:#182b49}"
        "table{width:100%;border-collapse:collapse}td,th{padding:10px;border:1px solid #ccd5e3;text-align:right;vertical-align:top}"
        "td:first-child{direction:ltr;text-align:left;font-family:monospace}th{background:#edf2fa}</style>"
        "<h1>راهنمای ورود " + escape(schema["label"]) + "</h1>"
        f"<p>CSV با UTF-8؛ حداکثر {MAX_ROWS} ردیف و {MAX_BYTES} بایت. سرستون‌ها را تغییر نام ندهید. قالب دانلودی فقط سرستون دارد و داده نمونه ثبت‌شدنی ندارد.</p>"
        "<p>تاریخ فایل میلادی ISO است. برای شناسه‌ها و گزینه‌ها مقدار فنی را وارد کنید؛ نام فارسی فقط راهنماست. عددها با ارقام انگلیسی و اعشار با نقطه باشند.</p>"
        "<p>ابتدا پیش‌نمایش بگیرید؛ تا وجود خطا هیچ سطری ثبت نمی‌شود. ورود فقط ایجاد می‌کند و تکرار را رد می‌کند؛ ویرایش رکورد موجود نیست.</p>"
        "<p>" + escape(schema["note"]) + "</p><p>ستون‌های اختیاری را می‌توانید با نام فنی جدول به قالب اضافه کنید. الزامات شرطی و قواعد سند در پیش‌نمایش بررسی می‌شوند.</p>"
        "<table><thead><tr><th>نام ستون CSV</th><th>عنوان فارسی</th><th>نیاز در فایل</th><th>روش تکمیل و مقادیر مجاز</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table></html>").encode("utf-8")
