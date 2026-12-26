"""Verify the real Frappe Excel export in memory, without database writes."""
import io
import json
import jdatetime
import frappe
from openpyxl import load_workbook
from test_support import init_site

init_site()
try:
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    frappe.local.lang = "fa"
    from frappe.desk.query_report import export_query
    from saeenaria_portal.services.actions import dashboard
    from saeenaria_portal.saeenaria_portal.report.portal_action_management.portal_action_management import REVIEW, TIMING
    owner = frappe.db.sql("SELECT responsible FROM `tabPortal Action` WHERE domain='inventory' LIMIT 1")[0][0]
    checks = []
    for filters in ({}, {"responsible":owner}, {"domain":"inventory", "responsible":owner}, {"responsible":owner,"from_date":"2026-10-01","to_date":"2026-10-31"}):
        frappe.local.form_dict = frappe._dict(report_name="Portal Action Management", file_format_type="Excel",
            filters=json.dumps(filters), custom_columns="[]", include_filters=0, include_hidden_columns=0,
            ignore_visible_idx=1, export_in_background=0)
        export_query()
        content = frappe.local.response.filecontent
        book = load_workbook(io.BytesIO(content), data_only=False)
        sheet = book.active
        values = list(sheet.values)
        header = next(row for row in values if "شناسه اقدام" in row)
        names = list(header)
        exported = {row[names.index("شناسه اقدام")]:dict(zip(names,row)) for row in values if row and row[0] and str(row[0]).startswith("ACT-")}
        expected = dashboard(domain=filters.get("domain"), responsible=filters.get("responsible"), start=filters.get("from_date"), end=filters.get("to_date"), mine=0)["actions"]
        assert set(exported) == {r.name for r in expected}
        for row in expected:
            got = exported[row.name]
            date = jdatetime.date.fromgregorian(date=frappe.utils.getdate(row.due_date)).strftime("%Y/%m/%d")
            assert got["موعد"] == date, f"Excel date is not Jalali: {got['موعد']!r}; expected {date}"
            assert got["وضعیت بررسی"] == REVIEW.get(row.review_status,"بررسی ثبت نشده")
            assert got["انجام در موعد"] == TIMING[row.timing_status]
            if row.completed_at:
                stamp = jdatetime.datetime.fromgregorian(datetime=frappe.utils.get_datetime(row.completed_at)).strftime("%Y/%m/%d %H:%M:%S")
                assert got["زمان ثبت تکمیل"] == stamp
            if row.completion_due_date:
                assert got["موعد هنگام تکمیل"] == jdatetime.date.fromgregorian(date=frappe.utils.getdate(row.completion_due_date)).strftime("%Y/%m/%d")
        assert not any(cell.data_type == "f" for cells in sheet for cell in cells), "Unexpected Excel formula"
        checks.append(len(expected))
        book.close()
    print(json.dumps(dict(result="PASS", exported_rows=checks, checks="native Excel endpoint, owner/domain/date scopes, Jalali dates and completion time, review/timing text, no formulas")))
finally:
    frappe.db.rollback()
    frappe.destroy()
