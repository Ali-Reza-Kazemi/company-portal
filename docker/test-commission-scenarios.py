"""Boundary and missing-data tests for the proposed payout, without Frappe or DB."""
import copy
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/'apps/saeenaria_portal/saeenaria_portal/sales_reports/commission_math.py'
spec=importlib.util.spec_from_file_location('commission_math',path)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class CommissionTests(unittest.TestCase):
    def invoice(self):
        return {'date':'2026-09-23','total_amount':1000000,'gross':1000000,'discount':0,'channel':'consumer'}

    def plan(self,*items):
        return [{'kind':k,'amount':a*10000,'date':d,'confirmed':True} for k,a,d in items]

    def test_cash_seven_days_and_confirmed_not_merely_promised(self):
        d=self.invoice()
        self.assertEqual(m.payment_score(d,self.plan(('cash',100,'2026-09-30')))['score'],100)
        self.assertIsNone(m.payment_score(d,self.plan(('cash',100,'2026-10-01')))['score'])
        self.assertEqual(m.payment_score(d,self.plan(('cash',100,'2026-10-01')),'sales_request')['score'],-50)
        p=self.plan(('cash',100,'2026-09-23'));p[0]['confirmed']=False
        self.assertIsNone(m.payment_score(d,p)['score'])

    def test_payment_baseline_full_cash_and_partial_scores(self):
        d=self.invoice()
        self.assertEqual(m.payment_score(d,self.plan(('cash',50,'2026-09-23'),('check',25,'2026-10-23'),('check',25,'2026-11-22')))['score'],0)
        self.assertAlmostEqual(m.payment_score(d,self.plan(('cash',75,'2026-09-23'),('check',25,'2026-10-23')))['score'],200/3)
        self.assertAlmostEqual(m.payment_score(d,self.plan(('cash',50,'2026-09-23'),('check',50,'2026-10-23')))['score'],100/3)

    def test_illegal_terms_unknown_and_management_are_not_assumed_penalties(self):
        d=self.invoice();p=self.plan(('cash',40,'2026-09-23'),('check',60,'2026-10-23'))
        self.assertIsNone(m.payment_score(d,p)['score'])
        self.assertIsNone(m.payment_score(d,p,'management')['score'])
        self.assertEqual(m.payment_score(d,p,'sales_request')['score'],-50)
        p=self.plan(('cash',50,'2026-09-23'),('check',50,'2026-11-22'))
        self.assertEqual(m.payment_score(d,p,'sales_request')['score'],-50)

    def test_incomplete_amount_does_not_get_a_zero_or_cash_score(self):
        self.assertIsNone(m.payment_score(self.invoice(),None)['score'])
        self.assertIsNone(m.payment_score(self.invoice(),self.plan(('cash',99,'2026-09-23')))['score'])

    def test_same_day_cheque_is_not_full_verified_cash(self):
        d=self.invoice()
        r=m.payment_score(d,self.plan(('cash',50,'2026-09-23'),('check',50,'2026-09-23')))
        self.assertLess(r['score'],100)
        self.assertIsNone(m.payment_score(d,self.plan(('cash',50,'2026-09-23'),('check',50,'2026-09-22')))['score'])

    def test_discount_breakpoints_and_negative_interpolation(self):
        d=self.invoice()
        for discount,score in [(0,100),(5,50),(10,0),(12,-20),(15,-50),(20,-50)]:
            d['discount']=discount*10000
            self.assertEqual(m.discount_score(d,'sales_request')['score'],score)
        self.assertIsNone(m.discount_score(d)['score'])
        d['channel']='reseller'
        for discount,score in [(0,100),(5,75),(10,50),(15,25),(20,0),(25,-25),(30,-50)]:
            d['discount']=discount*10000
            self.assertEqual(m.discount_score(d,'sales_request')['score'],score)

    def fixture(self):
        documents=[]
        for key,channel,amount,history in [('Sale:1','consumer',800000000,{'first':'2026-09-23'}),('Sale:2','reseller',400000000,{'first':'2025-01-01','last_before':'2025-01-01','first_month':'2026-09-23'})]:
            documents.append({'key':key,'date':'2026-09-23','seller':'s','customer_id':key,'channel':channel,'gross':amount,'amount':amount,'discount':0,'tax':0,'total_amount':amount,'is_repair':False,'excluded':False,'fully_returned':False,'history':history,'source_payments':[{'kind':'cash','date':'2026-09-23','amount':amount,'confirmed':True}]})
        source={'month':'1405-07','start':'2026-09-23','stored_targets':{'s':1000000000},'documents':documents}
        manual={'settings':{'rules_confirmed':True,'scope_confirmed':True,'history_confirmed':True},'people':{'s':{'target':1000000000,'target_confirmed':True,'rates_confirmed':True,'crm_audited':20,'crm_valid':20}}}
        rates={'s':[{'step':0,'threshold':0,'rate':.02}]}
        return source,manual,rates

    def result(self,source,manual,rates):
        return m.calculate(source,manual,rates,{'s':'کارشناس'})['summaries'][0]

    def test_full_path_ten_percent_budget_and_independent_base(self):
        s,p,t=self.fixture();r=self.result(s,p,t)
        self.assertEqual(r['score'],100);self.assertEqual(r['base_commission'],24000000)
        self.assertEqual(r['target_commission'],20000000);self.assertEqual(r['kpi_bonus'],2000000)
        self.assertEqual(r['combined'],26000000)
        p['people']['s']['crm_valid']=0;r=self.result(s,p,t)
        self.assertEqual(r['score'],90);self.assertEqual(r['kpi_bonus'],1800000)
        self.assertEqual(r['base_commission'],24000000)

    def test_direct_model_multiplies_base_and_uses_manager_weights(self):
        s,p,t=self.fixture();r=m.calculate(s,p,t,{'s':'کارشناس'},model='direct')['summaries'][0]
        self.assertEqual(r['model'],'direct')
        self.assertEqual(r['payable_commission'],r['combined'])
        self.assertEqual(r['combined'],round(r['base_commission']*r['score']/100))
        direct=m.calculate(s,p,t,{'s':'کارشناس'},model='direct')
        self.assertEqual(direct['weights'],m.DIRECT_WEIGHTS)

    def test_custom_model_uses_manager_weights_and_configurable_floor_ceiling(self):
        s,p,t=self.fixture();p['people']['s']['crm_valid']=0
        r=m.calculate(s,p,t,{'s':'کارشناس'},model='custom')['summaries'][0]
        self.assertEqual(r['model'],'custom');self.assertEqual(r['kpi_downside'],10);self.assertEqual(r['kpi_upside'],10)
        self.assertEqual(r['combined'],round(r['base_commission']*(.90+.20*r['score']/100)))
        p['settings']['kpi_downside']=20;p['settings']['kpi_upside']=5
        r2=m.calculate(s,p,t,{'s':'کارشناس'},model='custom')['summaries'][0]
        self.assertEqual(r2['combined'],round(r2['base_commission']*(.80+.25*r2['score']/100)))

    def test_zero_receivable_needs_no_payment_and_does_not_block_positive_sales(self):
        s,p,t=self.fixture();zero=copy.deepcopy(s['documents'][0]);zero.update(key='Sale:zero',amount=0,total_amount=0,discount=zero['gross'],source_payments=None)
        s['documents'].append(zero)
        r=m.calculate(s,p,t,{'s':'کارشناس'})
        d=next(d for d in r['documents'] if d['key']=='Sale:zero')
        self.assertTrue(d['payment_result']['not_applicable']);self.assertIsNone(d['payment_result']['score'])
        self.assertFalse(any(q['key']=='Sale:zero' for q in r['unresolved_queue']))
        self.assertEqual(r['summaries'][0]['scores']['payment'],100)
        self.assertEqual(r['summaries'][0]['payment_missing'],0)
        self.assertEqual(r['summaries'][0]['payment_total'],2)
        self.assertIsNotNone(d['discount_result'].get('raw_score'))

    def test_missing_target_and_missing_payment_never_become_zero_total(self):
        s,p,t=self.fixture();p['people']['s']['target_confirmed']=False;r=self.result(s,p,t)
        self.assertIsNone(r['kpi_bonus']);self.assertIsNone(r['combined'])
        s,p,t=self.fixture();s['documents'][0]['source_payments']=None;r=self.result(s,p,t)
        self.assertIsNone(r['scores']['payment']);self.assertIsNone(r['kpi_bonus'])
        self.assertEqual(r['base_commission'],24000000)

    def test_target_equality_is_zero_and_only_strictly_greater_is_full(self):
        s,p,t=self.fixture();p['people']['s']['target']=1200000000
        self.assertEqual(self.result(s,p,t)['scores']['above_target'],0)
        p['people']['s']['target']=1199999999
        self.assertEqual(self.result(s,p,t)['scores']['above_target'],100)

    def test_negative_component_reduces_other_components(self):
        s,p,t=self.fixture();p['people']['s']['score_overrides']={'payment':-50}
        r=self.result(s,p,t);self.assertEqual(r['score'],62.5);self.assertEqual(r['kpi_bonus'],1250000)

    def test_tier_boundary_exact_amount_and_below_first(self):
        tiers=[{'step':0,'threshold':0,'rate':.01},{'step':1,'threshold':100,'rate':.015}]
        self.assertEqual(m.pick_tier(99,tiers)['step'],0)
        self.assertEqual(m.pick_tier(100,tiers)['step'],1)

    def test_target_comes_from_unique_two_percent_row_not_step_number(self):
        s,p,t=self.fixture();p['people']['s'].pop('target');p['people']['s']['target_confirmed']=False
        t['s']=[{'step':0,'threshold':0,'rate':.01},{'step':3,'threshold':1000000000,'rate':.02},{'step':4,'threshold':1500000000,'rate':.025}]
        r=self.result(s,p,t)
        self.assertEqual(r['target'],1000000000);self.assertEqual(r['target_source'],'excel_2_percent')
        self.assertEqual(r['target_reference_step'],3);self.assertEqual(r['scores']['above_target'],100)
        self.assertEqual(r['target_commission'],20000000)
        t['s'].append({'step':10,'threshold':2000000000,'rate':.02})
        self.assertIsNone(self.result(s,p,t)['target'])

    def test_observed_history_scores_do_not_require_manual_reentry(self):
        s,p,t=self.fixture();p['settings']['history_confirmed']=False
        r=self.result(s,p,t)
        self.assertEqual(r['scores']['new_sales'],100);self.assertEqual(r['scores']['dormant_sales'],100)
        self.assertTrue(r['conditional'])

    def test_exception_raw_scores_are_explicitly_conditional_not_a_claim_of_fault(self):
        s,p,t=self.fixture();s['documents'][0]['discount']=120000000
        r=self.result(s,p,t)
        self.assertEqual(r['scores']['discount_consumer'],-50)
        self.assertGreater(r['exception_reviews'],0);self.assertTrue(r['conditional'])

    def test_unknown_saved_plan_does_not_hide_new_native_link(self):
        s,p,t=self.fixture();p['documents']={'Sale:1':{'payments':None,'note':'previously unknown'}}
        r=self.result(s,p,t);self.assertEqual(r['scores']['payment'],100)

    def test_negative_total_has_zero_floor_and_manual_provenance(self):
        s,p,t=self.fixture()
        p['people']['s']['score_overrides']={k:(-50 if k in ('payment','discount_consumer','discount_reseller') else 0) for k in m.WEIGHTS}
        r=self.result(s,p,t)
        self.assertEqual(r['score'],0);self.assertEqual(r['kpi_bonus'],0)
        self.assertEqual(r['score_sources']['payment'],'manual_score')
        self.assertEqual(r['base_commission'],24000000)

    def test_removing_old_returns_restores_their_tax_on_tax_inclusive_basis(self):
        s,p,t=self.fixture();d=copy.deepcopy(s['documents'][0])
        d.update(key='Return:3',amount=-100,commission_base=-100,tax=-10,gross=-100,discount=0,total_amount=-110,old_return_amount=100,old_return_tax=10,source_payments=None)
        s['documents'].append(d)
        p['settings'].update(include_tax=True,deduct_old_returns=False)
        self.assertEqual(self.result(s,p,t)['eligible_sales'],1200000000)

    def test_unassigned_rows_are_not_silently_counted_as_a_seller(self):
        s,p,t=self.fixture();s['documents'][0]['seller']=None
        r=m.calculate(s,p,t,{'s':'کارشناس'});self.assertEqual(r['unassigned'],1)
        self.assertEqual(r['summaries'][0]['eligible_sales'],400000000)


if __name__=='__main__':unittest.main()
