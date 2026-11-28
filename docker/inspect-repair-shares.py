"""Read-only regression against official Sepidar invoice 13534."""
import frappe
from saeenaria_portal.purchase_reports.calculations import exclude_repair_invoice_sales
from saeenaria_portal.purchase_reports.sources import QUERIES, connection, credentials, rows
from saeenaria_portal.repair_classification import annotate_share_warnings
from saeenaria_portal.sales_reports.calculations import calculate
from test_support import init_site

init_site()
try:
    with connection('sqlserver', credentials()) as conn:
        query = QUERIES['FactSales']['sql'].rstrip(';')
        sales = rows(conn, 'SELECT s.* FROM (' + query + ') s WHERE s.DocumentType=%s AND s.DocumentId IN (%s,%s)', ('Sale',56067,56126))
    snapshot = calculate(sales, [], [], {}, '2026-09-01', '2026-09-30', '2026-08-01', {})
    invoices = {r['key']:r for r in snapshot['invoices']}
    assert invoices['Sale:56126']['is_repair']
    assert not invoices['Sale:56067']['is_repair']
    assert len(sales) == 11
    assert len(exclude_repair_invoice_sales(sales)) == 1
    assert any('وحید' in name for name in invoices['Sale:56126']['commission_share_names'])
    invoices['Sale:56126']['repair_sales_seller'] = 'review-salesperson'
    annotate_share_warnings(snapshot['invoices'], {'review-salesperson': 'کارشناس فروش آزمایشی'})
    assert 'وحید' in invoices['Sale:56126']['share_review_warning']
    print({'official_invoice':13534,'document_id':56126,'repair_lines':10,'reason':invoices['Sale:56126']['repair_reason'],'same_number_unofficial_preserved':True})
finally:
    frappe.db.rollback()
    frappe.destroy()
