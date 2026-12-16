"""Exercise real save/report code in an isolated temporary private store."""
import copy
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import frappe
frappe.init(site='portal.localhost');frappe.connect();frappe.set_user('Administrator')
from saeenaria_portal.sales_reports import commission_service as service
from saeenaria_portal.sales_reports.commission_sources import SELLERS,MONTHS

try:
    original=service.load('source',None)
    sid=next(iter(SELLERS))
    doc=next(d for d in original['months']['1405-07']['documents'] if d['seller']==sid and not d['is_repair'] and not d['excluded'] and d['key'].startswith('Sale:'))
    with tempfile.TemporaryDirectory() as temp:
        with patch.object(service,'folder',return_value=Path(temp)):
            service.write('source',original)
            service.save('1405-07','person',sid,json.dumps({'target':1000000000,'target_confirmed':True,'crm_audited':10,'crm_valid':0,'score_overrides':{'payment':0},'note':'isolated test'}),0)
            data=service.report('1405-07')
            person=next(r for r in data['view']['summaries'] if r['seller']==sid)
            assert person['scores']['crm']==0 and person['scores']['payment']==0
            assert data['manual']['audit'][0]['by']=='Administrator'
            try:service.save('1405-07','person',sid,json.dumps({'note':'stale revision'}),0)
            except ValueError:pass
            else:raise AssertionError('stale revision accepted')
            original_amount=doc['total_amount']
            payment={'kind':'cash','date':doc['date'],'amount':original_amount,'confirmed':True}
            service.save('1405-07','document',doc['key'],json.dumps({'payments':[payment],'note':'isolated test confirmed payment'}),1)
            updated=service.report('1405-07')
            changed=next(d for d in updated['view']['documents'] if d['key']==doc['key'])
            assert changed['payment_result']['score']==100
            assert updated['manual']['revision']==2
            service.reset_document('1405-07',doc['key'],2,'isolated test reset')
            assert doc['key'] not in service.load('1405-07',{})['documents']
            for bad in [{'crm_audited':1,'crm_valid':2,'note':'bad'}, {'target':0,'target_confirmed':True,'note':'bad'}, {'score_overrides':{'payment':-51},'note':'bad'}]:
                try:service.clean_person(bad)
                except ValueError:pass
                else:raise AssertionError('invalid person accepted')
            assert service.clean_person({'new_sales_override':0,'note':'zero'})['new_sales_override']==0
            with patch.object(service,'can_edit',return_value=False):
                try:service.save('1405-07','settings','month',json.dumps({'note':'denied'}),3)
                except frappe.PermissionError:pass
                else:raise AssertionError('read-only user wrote inputs')
            with patch.object(service,'extract',side_effect=RuntimeError('test outage')):
                try:service.refresh()
                except frappe.ValidationError:pass
                else:raise AssertionError('source failure was hidden')
            assert service.load('source',None)==original
    print('Isolated save/read/reset, zero vs missing, audit, revision conflict, permissions and source-failure preservation passed. No live manual inputs changed.')
finally:
    frappe.db.rollback();frappe.destroy()
