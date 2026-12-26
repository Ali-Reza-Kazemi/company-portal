"""Read-only fixture CSV generation and business/permission fingerprints for UI checks."""
import csv
import hashlib
import io
import json
from uuid import uuid4
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql('ROLLBACK')
    frappe.db.sql('SET TRANSACTION READ ONLY')
    frappe.db.sql('START TRANSACTION WITH CONSISTENT SNAPSHOT')
    tables = ('Portal Action', 'Portal Metric', 'Portal Metric Value', 'Portal Record', 'Portal Activity Review', 'Portal Assignment', 'DocPerm', 'Custom DocPerm', 'Has Role')
    fingerprints = {}
    for table in tables:
        rows = frappe.db.sql(f'SELECT * FROM `tab{table}` ORDER BY name', as_dict=True)
        fingerprints[table] = dict(count=len(rows), sha256=hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest())
    users = frappe.db.sql('SELECT name,enabled,user_type FROM tabUser ORDER BY name', as_dict=True)
    fingerprints['user_access'] = hashlib.sha256(json.dumps(users, sort_keys=True).encode()).hexdigest()
    metric = frappe.db.sql('SELECT name,domain FROM `tabPortal Metric` ORDER BY name LIMIT 1', as_dict=True)[0]
    responsible = frappe.db.get_value('Portal Action', {'domain':metric.domain}, 'responsible') or 'Administrator'
    token = 'browser-preview-' + uuid4().hex[:12]
    rows = {
        'actions': dict(title='نمونه مرورگر؛ فقط پیش‌نمایش', domain=metric.domain, responsible=responsible, due_date='2099-01-15', schedule_key=token, is_demo=1),
        'metric-values': dict(domain=metric.domain, metric=metric.name, period_start='2098-02-01', period_end='2098-02-28', data_status='Valid', actual=7, is_demo=1),
        'records': dict(domain=metric.domain, title='نمونه مرورگر؛ فقط پیش‌نمایش', record_type='Ticket', external_id=token, record_date=frappe.utils.today(), is_demo=1),
    }
    files = {}
    for slug, row in rows.items():
        for invalid in (False, True):
            sample = dict(row)
            if invalid:
                sample['schedule_key' if slug == 'actions' else 'actual' if slug == 'metric-values' else 'external_id'] = ''
            output = io.StringIO(newline='')
            writer = csv.DictWriter(output, fieldnames=list(sample)); writer.writeheader(); writer.writerow(sample)
            files[slug + ('-invalid' if invalid else '-valid') + '.csv'] = '\ufeff' + output.getvalue()
    print(json.dumps(dict(fingerprints=fingerprints, files=files), ensure_ascii=False))
finally:
    frappe.db.rollback()
    frappe.destroy()
