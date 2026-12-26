"""Local CSV contract and downloadable help checks; fixture writes always roll back."""
import csv
import io
import frappe
from test_support import init_site

init_site()
from saeenaria_portal.testing import portal_fixtures
from saeenaria_portal.import_schema import catalog, FIELDS, template_csv, guide_html
from saeenaria_portal.imports import import_csv, import_catalog, download_import_help, readable_error

def snapshot():
    return {name: frappe.db.sql(f'SELECT * FROM `tab{name}` ORDER BY name', as_dict=True)
            for name in ('Portal Action', 'Portal Metric', 'Portal Metric Value', 'Portal Record', 'Portal Activity Review', 'User', 'Has Role', 'DocPerm', 'Custom DocPerm', 'Portal Assignment')}

def content(row):
    output = io.StringIO(); writer = csv.DictWriter(output, fieldnames=list(row)); writer.writeheader(); writer.writerow(row)
    return output.getvalue()

try:
    before = snapshot()
    schemas = catalog()
    assert len(schemas) == 3
    for schema in schemas:
        doctype = schema['doctype']
        header = next(csv.reader(io.StringIO(template_csv(schema).decode('utf-8-sig'))))
        assert set(header) <= FIELDS[doctype]
        assert {f['name'] for f in schema['fields'] if f['required']} <= set(header)
        guide = guide_html(schema).decode('utf-8')
        assert all(f['name'] in guide for f in schema['fields'])
        for kind in ('template', 'guide'):
            download_import_help(doctype, kind)
            assert frappe.local.response.filecontent == (template_csv(schema) if kind == 'template' else guide_html(schema))
            assert frappe.local.response.filename.endswith('.csv' if kind == 'template' else '.html')
    with portal_fixtures() as fixture:
        metric = frappe.get_doc(dict(doctype='Portal Metric', domain=fixture.domains[0], title='CSV test', definition='Rollback fixture', unit='count', direction='Higher', frequency='Monthly')).insert()
        frappe.set_user(fixture.employee)
        assert len(import_catalog()['schemas']) == 3
        rows = {
            'Portal Action': dict(title='CSV test', domain=fixture.domains[0], responsible=fixture.employee, due_date='2099-01-15', schedule_key=fixture.token, is_demo=1),
            'Portal Metric Value': dict(domain=fixture.domains[0], metric=metric.name, period_start='2099-01-01', period_end='2099-01-31', data_status='Valid', actual=7, is_demo=1),
            'Portal Record': dict(domain=fixture.domains[0], title='CSV test', record_type='Ticket', external_id=fixture.token, record_date='2099-01-15', is_demo=1),
        }
        for doctype, row in rows.items():
            counts = {name:frappe.db.count(name) for name in rows}
            result = import_csv(doctype, content(row))
            assert result['valid'], (doctype, result)
            assert result['created'] == 0
            assert counts == {name:frappe.db.count(name) for name in rows}
            result = import_csv(doctype, content(row), confirm=1)
            assert result['created'] == 1, (doctype, result)
            duplicate = import_csv(doctype, content(row))
            assert not duplicate['valid'] and duplicate['created'] == 0
            assert 'message' in duplicate['errors'][0] and 'error' in duplicate['errors'][0]
            assert 'INSERT INTO' not in duplicate['errors'][0]['message']
        action = dict(rows['Portal Action'], schedule_key=fixture.token+'-bad', responsible=fixture.other)
        denied = import_csv('Portal Action', content(action))
        assert not denied['valid']
        target = dict(rows['Portal Metric Value'], has_target=1, target=10)
        assert not import_csv('Portal Metric Value', content(target))['valid']
        missing = dict(rows['Portal Action']); missing.pop('schedule_key')
        error = import_csv('Portal Action', content(missing))['errors'][0]
        assert error['row'] == 2 and 'schedule_key' in error['message']
        try:
            import_csv('Portal Action', 'unknown\nvalue\n')
            raise AssertionError('Unknown header accepted')
        except frappe.ValidationError:
            pass
    frappe.set_user('Guest')
    try:
        import_catalog()
        raise AssertionError('Guest received catalog')
    except frappe.PermissionError:
        pass
    frappe.set_user('Administrator')
    assert before == snapshot(), 'Persistent data or permissions changed'
    print('PASS: three templates/guides, three preview/confirm/duplicate flows, scope and target restrictions, readable errors; fixture rollback and unchanged data/permissions')
finally:
    frappe.db.rollback()
    frappe.destroy()
