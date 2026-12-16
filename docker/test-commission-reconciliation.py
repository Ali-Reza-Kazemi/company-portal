"""Conservation, native graph, ambiguity and explicit-reference tests; no DB."""
import copy
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/'apps/saeenaria_portal/saeenaria_portal/sales_reports/commission_payments.py'
spec=importlib.util.spec_from_file_location('payments',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ReconciliationTests(unittest.TestCase):
    def invoice(self,iid=1,total=100):
        return {'InvoiceId':iid,'Number':100+iid,'NetPriceInBaseCurrency':total,'CurrencyRef':1,'Rate':1,'party_dl':50}
    def receipt(self,rid=10,total=100,description=''):
        return {'ReceiptHeaderId':rid,'State':2,'Type':1,'Rate':1,'DlRef':50,'CurrencyRef':1,'TotalAmountInBaseCurrency':total,'receipt_base':total,'DiscountInBaseCurrency':0,'Description':description}
    def part(self,rid=10,amount=100,kind='cash',when='2026-09-23',pid='draft:20'):
        return {'receipt_id':rid,'component_id':pid,'amount':amount,'kind':kind,'date':when,**({'state':4} if kind=='check' else {})}
    def debit(self,iid=1,amount=100,gid=1,row=1):
        return {'PartyAccountSettlementID':gid,'PartyAccountSettlementItemID':row,'DebitEntityType':1,'DebitEntityRef':iid,'CreditEntityType':None,'CreditEntityRef':None,'CurrencyRef':1,'amount_base':amount}
    def credit(self,rid=10,amount=100,gid=1,row=2):
        return {'PartyAccountSettlementID':gid,'PartyAccountSettlementItemID':row,'DebitEntityType':None,'DebitEntityRef':None,'CreditEntityType':23,'CreditEntityRef':rid,'CurrencyRef':1,'amount_base':amount}
    def run_case(self,invoices=None,ledger=None,receipts=None,parts=None,usage=None,history=None):
        invoices=invoices or [self.invoice()]
        return m.reconcile(invoices,ledger if ledger is not None else [self.debit(),self.credit()],receipts if receipts is not None else [self.receipt()],parts if parts is not None else [self.part()],usage if usage is not None else [{'CreditEntityRef':10,'amount_base':100}],history if history is not None else invoices)
    def test_exact_native_receipt_is_automatic(self):
        r=self.run_case()['Sale:1'];self.assertEqual(r['status'],'automatic');self.assertEqual(r['payments'][0]['amount'],100)
    def test_partial_source_preserved_and_no_free_zero(self):
        r=self.run_case(invoices=[self.invoice(total=100000000)],receipts=[self.receipt(total=60000000)],parts=[self.part(amount=60000000)],ledger=[self.debit(amount=60000000),self.credit(amount=60000000)],usage=[{'CreditEntityRef':10,'amount_base':60000000}])['Sale:1']
        self.assertEqual(r['status'],'partial');self.assertEqual(r['covered'],60000000);self.assertEqual(r['remaining'],40000000);self.assertIsNone(r['payments'])
    def test_small_balance_waiver_strict_boundary(self):
        for remaining,expected in [(9999999,'automatic'),(10000000,'partial')]:
            paid=100000000-remaining
            r=self.run_case(invoices=[self.invoice(total=100000000)],receipts=[self.receipt(total=paid)],parts=[self.part(amount=paid)],ledger=[self.debit(amount=paid),self.credit(amount=paid)],usage=[{'CreditEntityRef':10,'amount_base':paid}])['Sale:1']
            self.assertEqual(r['status'],expected)
            self.assertEqual(r['waived_balance'],remaining if expected=='automatic' else 0)
    def test_approximate_ten_percent_unique_and_not_ambiguous(self):
        i=dict(self.invoice(total=100000000),Date='2026-09-23');r=dict(self.receipt(total=109000000),Date='2026-09-25')
        result=self.run_case(invoices=[i],receipts=[r],parts=[self.part(amount=109000000)],ledger=[],usage=[])['Sale:1']
        self.assertTrue(result['approximate']);self.assertEqual(result['status'],'automatic');self.assertEqual(sum(p['amount'] for p in result['payments']),100000000)
        result=self.run_case(invoices=[i,dict(i,InvoiceId=2)],receipts=[r],parts=[self.part(amount=109000000)],ledger=[],usage=[])
        self.assertIsNone(result['Sale:1']['payments']);self.assertIsNone(result['Sale:2']['payments'])
    def test_one_receipt_two_invoices_homogeneous_allocates_exact_native_debits(self):
        r=self.run_case(invoices=[self.invoice(1,40),self.invoice(2,60)],ledger=[self.debit(1,40),self.debit(2,60,row=2),self.credit(row=3)])
        self.assertEqual(r['Sale:1']['covered'],40);self.assertEqual(r['Sale:2']['covered'],60)
        self.assertEqual(r['Sale:1']['status'],'automatic');self.assertEqual(r['Sale:2']['status'],'automatic')
    def test_shared_mixed_cash_cheque_is_not_proportionally_split(self):
        parts=[self.part(amount=50),self.part(amount=50,kind='check',when='2026-10-23',pid='check:21')]
        r=self.run_case(invoices=[self.invoice(1,40),self.invoice(2,60)],ledger=[self.debit(1,40),self.debit(2,60,row=2),self.credit(row=3)],parts=parts)
        self.assertIsNone(r['Sale:1']['payments']);self.assertIsNone(r['Sale:2']['payments'])
    def test_duplicate_debit_rows_same_invoice_do_not_repeat_credit(self):
        parts=[self.part(amount=50),self.part(amount=50,kind='check',when='2026-10-23',pid='check:21')]
        r=self.run_case(ledger=[self.debit(amount=40),self.debit(amount=60,row=3),self.credit()],parts=parts)['Sale:1']
        self.assertEqual(r['status'],'automatic');self.assertEqual(sum(p['amount'] for p in r['payments']),100)
    def test_global_allocations_outside_window_cannot_overdraw_receipt(self):
        r=self.run_case(usage=[{'CreditEntityRef':10,'amount_base':100},{'CreditEntityRef':10,'amount_base':10}])['Sale:1']
        self.assertIsNone(r['payments']);self.assertTrue(any('بیشتر' in x for x in r['reasons']))
    def test_no_amount_only_matching_and_no_bare_customer_matching(self):
        r=self.run_case(ledger=[],usage=[])['Sale:1'];self.assertEqual(r['status'],'unresolved')
    def test_explicit_description_unique_customer_and_history_can_link(self):
        r=self.run_case(ledger=[],usage=[],receipts=[self.receipt(description='بابت فاکتور شماره ۱۰۱')])['Sale:1']
        self.assertEqual(r['status'],'automatic');self.assertEqual(r['proofs'][0]['method'],'explicit_invoice_description')
        hist=[self.invoice(),dict(self.invoice(2),Number=101)]
        self.assertIsNone(self.run_case(ledger=[],usage=[],receipts=[self.receipt(description='فاکتور 101')],history=hist)['Sale:1']['payments'])
    def test_description_cannot_reuse_already_allocated_receipt(self):
        r=self.run_case(ledger=[],usage=[{'CreditEntityRef':10,'amount_base':1}],receipts=[self.receipt(description='فاکتور 101')])['Sale:1']
        self.assertIsNone(r['payments'])
    def test_multiple_refs_and_preinvoice_not_confused_with_invoice(self):
        self.assertEqual(m.invoice_references('پیش‌فاکتور 101'),set())
        self.assertEqual(m.invoice_references('فاکتورهای ۱۰۱ و ۱۰۲'),{'101','102'})
        self.assertEqual(m.quotation_references('پیش فاکتور ۱۰۱ و ۱۰۲'),{'101','102'})
        self.assertIsNone(self.run_case(ledger=[],usage=[],receipts=[self.receipt(description='فاکتور 101 و 102')])['Sale:1']['payments'])
    def test_unique_quotation_to_final_invoice_can_link_and_split_quotation_cannot(self):
        hist=[dict(self.invoice(),quotation_number=500)]
        r=self.run_case(ledger=[],usage=[],receipts=[self.receipt(description='پیش‌فاکتور ۵۰۰')],history=hist)['Sale:1']
        self.assertEqual(r['status'],'automatic');self.assertEqual(r['proofs'][0]['method'],'explicit_quotation_description')
        hist.append(dict(self.invoice(2),quotation_number=500))
        self.assertIsNone(self.run_case(ledger=[],usage=[],receipts=[self.receipt(description='پیش فاکتور 500')],history=hist)['Sale:1']['payments'])
    def test_wrong_party_draft_receipt_and_bad_cheque_remain_unresolved(self):
        for receipt in [dict(self.receipt(),DlRef=99),dict(self.receipt(),State=1),dict(self.receipt(),DiscountInBaseCurrency=1)]:
            self.assertIsNone(self.run_case(receipts=[receipt])['Sale:1']['payments'])
        bad=dict(self.part(kind='check'),state=64)
        self.assertIsNone(self.run_case(parts=[bad])['Sale:1']['payments'])
    def test_complete_native_allocation_wins_over_extra_unallocated_description(self):
        receipts=[self.receipt(),self.receipt(11,10,'فاکتور 101')]
        parts=[self.part(),self.part(11,10,pid='draft:21')]
        r=self.run_case(receipts=receipts,parts=parts)['Sale:1']
        self.assertEqual(r['status'],'automatic');self.assertEqual(r['covered'],100)
    def test_cash_pool_many_to_many_is_determinate_only_for_identical_timing(self):
        invoices=[self.invoice(1,40),self.invoice(2,60)];ledger=[self.debit(1,40),self.debit(2,60,row=3),self.credit(10,50,row=2),self.credit(11,50,row=4)]
        receipts=[self.receipt(10,50),self.receipt(11,50)];parts=[self.part(10,50),self.part(11,50,pid='draft:21')];usage=[{'CreditEntityRef':10,'amount_base':50},{'CreditEntityRef':11,'amount_base':50}]
        r=self.run_case(invoices,ledger,receipts,parts,usage)
        self.assertEqual(r['Sale:1']['status'],'automatic');self.assertEqual(r['Sale:2']['covered'],60)
        parts[1]['date']='2026-10-23'
        r=self.run_case(invoices,ledger,receipts,parts,usage)
        self.assertIsNone(r['Sale:1']['payments'])


if __name__=='__main__':unittest.main()
