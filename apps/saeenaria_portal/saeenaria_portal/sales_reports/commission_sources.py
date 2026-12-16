"""Read-only Sepidar extraction for the three requested months; no CRM refresh."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone, timedelta

from . import service
from .commission_payments import reconcile
from saeenaria_portal.purchase_reports.sources import connection, credentials, rows, QUERIES

MONTHS = ('1405-06', '1405-07', '1405-08')
SELLERS = {
    'c6c3b5d7-b770-4529-806b-da52ec070857': 'دودل',
    'a99022f1-1ad3-4483-bf26-7962571679ee': 'زندی‌پور (زندی)',
    '904ba223-a761-4bb4-bd15-068691c82ea2': 'تقی‌پور',
    '7a084dd2-bae7-4a27-978a-54444958553c': 'صادقیان',
}


SEPIDAR_CUSTOMER_GROUP_SELLERS = {
    157: 'c6c3b5d7-b770-4529-806b-da52ec070857',  # خانم دودل
    738: 'a99022f1-1ad3-4483-bf26-7962571679ee',  # زندی پور
    776: '904ba223-a761-4bb4-bd15-068691c82ea2',  # زهراء تقی پور
    179: '7a084dd2-bae7-4a27-978a-54444958553c',  # خانم صادقیان
}


def load_sepidar_customer_roster():
    """Read active Sepidar customers using the verified Party view/group map."""
    with connection('sqlserver', credentials()) as conn:
        records = rows(conn, "SELECT p.PartyId customer_id,p.CustomerGroupingRef group_id FROM GNR.vwParty p WHERE p.IsCustomer=1 AND p.IsActive=1")
    roster = {sid: set() for sid in SEPIDAR_CUSTOMER_GROUP_SELLERS.values()}
    unassigned = 0
    for record in records:
        sid = SEPIDAR_CUSTOMER_GROUP_SELLERS.get(record.get('group_id'))
        if sid:
            roster[sid].add(str(record['customer_id']))
        else:
            unassigned += 1
    return {sid: sorted(ids) for sid, ids in roster.items()}, {
        'source': 'Sepidar GNR.vwParty',
        'rule': 'IsCustomer=1 و IsActive=1 و گروه مشتری چهار کارشناس',
        'active_customer_rows': len(records),
        'unassigned_or_out_of_scope': unassigned,
    }


def extract():
    config = service.settings()
    snapshots = {m: service.read_latest(m) for m in MONTHS}
    if not all(snapshots.values()):
        raise ValueError('گزارش ذخیره‌شده هر سه ماه برای نگاشت کارشناسان لازم است')
    spans = {m: service.bounds(m) for m in MONTHS}
    start = spans[MONTHS[0]][1]
    upper = spans[MONTHS[-1]][2] + timedelta(days=1)
    with connection('sqlserver', credentials()) as conn:
        sales = rows(conn, 'SELECT s.* FROM (' + QUERIES['FactSales']['sql'].rstrip(';') +
                     ') s WHERE s.DocumentDate>=%s AND s.DocumentDate<%s', (start, upper))
        identities = [(r['DocumentType'], str(r['DocumentItemId'])) for r in sales]
        if len(set(identities)) != len(identities):
            raise ValueError('ردیف تکراری در منبع فروش؛ محاسبه متوقف شد')
        calendar = rows(conn, 'SELECT Miladi,Jalali_1 FROM GNR.DimDate WHERE Miladi>=%s AND Miladi<=%s', (start, upper))
        quotes = rows(conn, 'SELECT i.InvoiceId,q.QuotationId FROM SLS.Invoice i LEFT JOIN SLS.Quotation q ON q.QuotationId=i.QuotationRef WHERE i.State=1 AND i.Date>=%s AND i.Date<%s', (start, upper))
        quote_map = {str(r['InvoiceId']): r['QuotationId'] for r in quotes}
        links = rows(conn, 'SELECT r.ReturnedInvoiceId,ri.ReturnedInvoiceItemID,i.InvoiceId original_id,i.Date original_date,ri.PriceInBaseCurrency-ri.DiscountInBaseCurrency amount,ISNULL(ri.TaxInBaseCurrency,0)+ISNULL(ri.DutyInBaseCurrency,0) tax FROM SLS.ReturnedInvoice r JOIN SLS.ReturnedInvoiceItem ri ON ri.ReturnedInvoiceRef=r.ReturnedInvoiceId LEFT JOIN SLS.InvoiceItem ii ON ii.InvoiceItemID=ri.InvoiceItemRef LEFT JOIN SLS.Invoice i ON i.InvoiceId=ii.InvoiceRef WHERE r.Date>=%s AND r.Date<%s', (start, upper))
        control = rows(conn, 'SELECT i.InvoiceId,i.Date,i.PriceInBaseCurrency gross,i.DiscountInBaseCurrency discount,i.TaxInBaseCurrency tax,i.DutyInBaseCurrency duty,i.NetPriceInBaseCurrency net,i.AdditionInBaseCurrency addition,SUM(ii.PriceInBaseCurrency) line_gross,SUM(ii.DiscountInBaseCurrency) line_discount,SUM(ii.TaxInBaseCurrency) line_tax,SUM(ii.DutyInBaseCurrency) line_duty,SUM(ii.NetPriceInBaseCurrency) line_net,SUM(ii.AdditionInBaseCurrency) line_addition FROM SLS.Invoice i JOIN SLS.InvoiceItem ii ON ii.InvoiceRef=i.InvoiceId WHERE i.State=1 AND i.Date>=%s AND i.Date<%s GROUP BY i.InvoiceId,i.Date,i.PriceInBaseCurrency,i.DiscountInBaseCurrency,i.TaxInBaseCurrency,i.DutyInBaseCurrency,i.NetPriceInBaseCurrency,i.AdditionInBaseCurrency', (start, upper))
        # Native view definitions and FMK.Lookup explicitly establish these
        # polymorphic types. IsSettled is NOT a paid/unpaid filter: Sepidar's own
        # fnInvoiceRemaining counts the allocation rows without that predicate.
        semantics = rows(conn, "SELECT Type,Code,Title FROM FMK.Lookup WHERE Type IN ('PartyAccountSettlementItemDebitCreditEntityType','ReceiptChequeState','HeaderState','ReceiptType','InvoiceSettlementType')")
        invoice_headers = rows(conn, 'SELECT i.InvoiceId,i.Number,i.Date,i.CurrencyRef,i.Rate,i.NetPriceInBaseCurrency,i.SettlementType,p.DLRef party_dl FROM SLS.Invoice i JOIN GNR.Party p ON p.PartyId=i.CustomerPartyRef WHERE i.State=1 AND i.Date>=%s AND i.Date<%s', (start,upper))
        invoice_history = rows(conn, 'SELECT i.InvoiceId,i.Number,p.DLRef party_dl,q.Number quotation_number FROM SLS.Invoice i JOIN GNR.Party p ON p.PartyId=i.CustomerPartyRef LEFT JOIN SLS.Quotation q ON q.QuotationId=i.QuotationRef WHERE i.CustomerPartyRef IN (SELECT CustomerPartyRef FROM SLS.Invoice WHERE State=1 AND Date>=%s AND Date<%s)', (start,upper))
        settlements = rows(conn, 'SELECT h.PartyAccountSettlementID,h.Date,h.State,x.CurrencyRef,h.Rate,x.PartyAccountSettlementItemID,x.Amount,GNR.fnCalcAmountInBaseCurrency(x.Amount,h.Rate) amount_base,x.DebitEntityType,x.DebitEntityRef,x.CreditEntityType,x.CreditEntityRef,x.IsSettled,i.InvoiceId matched_invoice FROM RPA.PartyAccountSettlement h JOIN RPA.PartyAccountSettlementItem x ON x.PartyAccountSettlementRef=h.PartyAccountSettlementID LEFT JOIN SLS.Invoice i ON i.InvoiceId=x.DebitEntityRef AND x.DebitEntityType=1 AND i.CustomerPartyRef=h.PartyRef WHERE EXISTS (SELECT 1 FROM RPA.PartyAccountSettlementItem d JOIN SLS.Invoice iv ON iv.InvoiceId=d.DebitEntityRef AND d.DebitEntityType=1 AND iv.CustomerPartyRef=h.PartyRef WHERE d.PartyAccountSettlementRef=h.PartyAccountSettlementID AND iv.State=1 AND iv.Date>=%s AND iv.Date<%s)', (start, upper))
        # Also inspect unallocated receipts for explicit invoice numbers in their
        # descriptions. Customer/amount-only candidates are never auto-linked.
        receipts = rows(conn, 'SELECT r.ReceiptHeaderId,r.Type,r.Date,r.State,r.DlRef,r.CurrencyRef,r.Rate,r.Description,r.AmountInBaseCurrency,r.DiscountInBaseCurrency,r.TotalAmountInBaseCurrency,GNR.fnCalcAmountInBaseCurrency(r.ReceiptAmount,r.Rate) receipt_base FROM RPA.ReceiptHeader r WHERE r.ReceiptHeaderId IN (SELECT x.CreditEntityRef FROM RPA.PartyAccountSettlementItem x WHERE x.CreditEntityType=23 AND x.PartyAccountSettlementRef IN (SELECT d.PartyAccountSettlementRef FROM RPA.PartyAccountSettlementItem d JOIN SLS.Invoice i ON i.InvoiceId=d.DebitEntityRef WHERE d.DebitEntityType=1 AND i.State=1 AND i.Date>=%s AND i.Date<%s)) OR (r.DlRef IN (SELECT p.DLRef FROM SLS.Invoice i JOIN GNR.Party p ON p.PartyId=i.CustomerPartyRef WHERE i.State=1 AND i.Date>=%s AND i.Date<%s) AND r.Date>=%s)', (start,upper,start,upper,start-timedelta(days=365)))
        receipt_ids=sorted({int(r['ReceiptHeaderId']) for r in receipts})
        drafts,cheques,poses,petty,usage = [],[],[],[],[]
        for offset in range(0, len(receipt_ids), 400):
            batch = receipt_ids[offset:offset+400]
            marks = ','.join(['%s'] * len(batch))
            drafts += rows(conn, 'SELECT ReceiptDraftId,ReceiptHeaderRef,Date,AmountInBaseCurrency FROM RPA.ReceiptDraft WHERE ReceiptHeaderRef IN ('+marks+')', tuple(batch))
            cheques += rows(conn, 'SELECT ReceiptChequeId,ReceiptHeaderRef,Date,HeaderDate,AmountInBaseCurrency,State,IsGuarantee FROM RPA.ReceiptCheque WHERE ReceiptHeaderRef IN ('+marks+')', tuple(batch))
            poses += rows(conn, 'SELECT ReceiptPosId,ReceiptHeaderRef,HeaderDate,AmountInBaseCurrency FROM RPA.ReceiptPos WHERE ReceiptHeaderRef IN ('+marks+')', tuple(batch))
            petty += rows(conn, 'SELECT ReceiptPettyCashId,ReceiptHeaderRef,AmountInBaseCurrency FROM RPA.ReceiptPettyCash WHERE ReceiptHeaderRef IN ('+marks+')', tuple(batch))
            # This includes allocations outside the three-month report window,
            # preventing a shared receipt from being spent twice in the report.
            usage += rows(conn, 'SELECT x.PartyAccountSettlementItemID,x.PartyAccountSettlementRef,x.CreditEntityRef,GNR.fnCalcAmountInBaseCurrency(x.Amount,h.Rate) amount_base FROM RPA.PartyAccountSettlementItem x JOIN RPA.PartyAccountSettlement h ON h.PartyAccountSettlementID=x.PartyAccountSettlementRef WHERE x.CreditEntityType=23 AND x.CreditEntityRef IN ('+marks+')', tuple(batch))
        shreds = rows(conn, 'SELECT s.TargetRef invoice_id,x.ShredItemID,x.Amount,x.UsanceDate,x.IsPaid,x.PaidDate,x.ReceiptRef,x.PartySettlementRef FROM GNR.Shred s JOIN GNR.ShredItem x ON x.ShredRef=s.ShredID JOIN SLS.Invoice i ON i.InvoiceId=s.TargetRef WHERE s.[Key]=1 AND i.State=1 AND i.Date>=%s AND i.Date<%s', (start,upper))
        direct = {}
        for table, fields in [
            ('InvoiceReceiptInfo', 'r.InvoiceReceiptInfoID,r.InvoiceRef,r.Discount,r.Amount,r.DraftAmount,r.PartyAccountSettlementItemRef'),
            ('InvoiceReceiptChequeInfo', 'r.InvoiceReceiptChequeInfoId,r.InvoiceRef,r.Amount,r.Date,r.PartyAccountSettlementItemRef'),
            ('InvoiceReceiptPosInfo', 'r.InvoiceReceiptPosInfoId,r.InvoiceRef,r.Amount,r.PartyAccountSettlementItemRef'),
        ]:
            direct[table] = rows(conn, 'SELECT '+fields+' FROM SLS.'+table+' r JOIN SLS.Invoice i ON i.InvoiceId=r.InvoiceRef WHERE i.State=1 AND i.Date>=%s AND i.Date<%s', (start, upper))
        history_by_month = {}
        for m, (_, lo, hi, _) in spans.items():
            cutoff = hi + timedelta(days=1)
            valid = rows(conn, "WITH R AS (SELECT ri.InvoiceItemRef,SUM(ri.Quantity) qty FROM SLS.ReturnedInvoiceItem ri JOIN SLS.ReturnedInvoice r ON r.ReturnedInvoiceId=ri.ReturnedInvoiceRef WHERE r.Date<%s AND ri.InvoiceItemRef IS NOT NULL GROUP BY ri.InvoiceItemRef) SELECT i.InvoiceId,i.CustomerPartyRef,CAST(i.Date AS date) purchase_date FROM SLS.Invoice i JOIN SLS.InvoiceItem ii ON ii.InvoiceRef=i.InvoiceId LEFT JOIN R ON R.InvoiceItemRef=ii.InvoiceItemID WHERE i.State=1 AND i.Date<%s AND ii.Quantity>COALESCE(R.qty,0) AND NOT EXISTS (SELECT 1 FROM SLS.InvoiceItem x JOIN INV.Item it ON it.ItemID=x.ItemRef WHERE x.InvoiceRef=i.InvoiceId AND LOWER(it.Title) LIKE '%%kh%%') AND NOT EXISTS (SELECT 1 FROM SLS.InvoiceCommissionBroker b WHERE b.InvoiceRef=i.InvoiceId AND b.PartyRef IN (8573,4762,4398)) GROUP BY i.InvoiceId,i.CustomerPartyRef,CAST(i.Date AS date)", (cutoff, cutoff))
            customers = {}
            valid_ids = []
            for record in valid:
                customer, date = str(record['CustomerPartyRef']), str(record['purchase_date'])[:10]
                h = customers.setdefault(customer, {'first': date, 'last_before': None, 'first_month': None})
                h['first'] = min(h['first'], date)
                if date < str(lo):
                    h['last_before'] = max(h['last_before'] or date, date)
                else:
                    h['first_month'] = min(h['first_month'] or date, date)
                    valid_ids.append('Sale:'+str(record['InvoiceId']))
            history_by_month[m] = {'customers': customers, 'valid_sale_ids': valid_ids, 'history_start': min((str(r['purchase_date'])[:10] for r in valid), default=None)}
    by_document = defaultdict(list)
    for r in sales:
        by_document[r['DocumentType']+':'+str(r['DocumentId'])].append(r)
    link_map = {str(r['ReturnedInvoiceItemID']): r for r in links}
    settlement_groups = defaultdict(list)
    for record in settlements:
        settlement_groups[str(record['PartyAccountSettlementID'])].append(record)
    receipt_map = {str(r['ReceiptHeaderId']): r for r in receipts}
    components=[]
    for r in receipts:
        if r['AmountInBaseCurrency']:
            components.append({'receipt_id':r['ReceiptHeaderId'],'component_id':'cash:'+str(r['ReceiptHeaderId']),'kind':'cash','date':r['Date'],'amount':r['AmountInBaseCurrency']})
    for r in drafts:
        components.append({'receipt_id':r['ReceiptHeaderRef'],'component_id':'draft:'+str(r['ReceiptDraftId']),'kind':'cash','date':r['Date'],'amount':r['AmountInBaseCurrency']})
    for r in cheques:
        components.append({'receipt_id':r['ReceiptHeaderRef'],'component_id':'check:'+str(r['ReceiptChequeId']),'kind':'check','date':r['Date'],'amount':r['AmountInBaseCurrency'],'state':r['State'],'guarantee':r['IsGuarantee']})
    for r in poses:
        components.append({'receipt_id':r['ReceiptHeaderRef'],'component_id':'pos:'+str(r['ReceiptPosId']),'kind':'cash','date':r['HeaderDate'],'amount':r['AmountInBaseCurrency']})
    for r in petty:
        h=receipt_map[str(r['ReceiptHeaderRef'])]
        components.append({'receipt_id':r['ReceiptHeaderRef'],'component_id':'petty:'+str(r['ReceiptPettyCashId']),'kind':'cash','date':h['Date'],'amount':r['AmountInBaseCurrency']})
    payment_links=reconcile(invoice_headers,settlements,receipts,components,usage,invoice_history,shreds)
    evidence = defaultdict(list)
    for identity, records in settlement_groups.items():
        invoices = {str(r['matched_invoice']) for r in records if r.get('matched_invoice')}
        credits = [r for r in records if r['CreditEntityType'] is not None]
        for invoice in invoices:
            related_receipts = [receipt_map[str(r['CreditEntityRef'])] for r in credits if r['CreditEntityType'] == 23 and str(r['CreditEntityRef']) in receipt_map]
            heads = {str(r['ReceiptHeaderId']) for r in related_receipts}
            evidence['Sale:'+invoice].append({
                'settlement_id': identity, 'date': str(records[0]['Date'])[:10],
                'state': records[0]['State'], 'invoice_count': len(invoices),
                'items': records, 'receipt_candidates': related_receipts,
                'draft_candidates': [r for r in drafts if str(r['ReceiptHeaderRef']) in heads],
                'cheque_candidates': [r for r in cheques if str(r['ReceiptHeaderRef']) in heads],
                'warning': 'نوع ۱ فاکتور و ۲۳ دریافت در Lookup و View رسمی سپیدار احراز شد؛ نتیجه تخصیص در گزارش تطبیق ثبت است',
            })
    months = {}
    for m, (_, lo, hi, prev) in spans.items():
        snap = deepcopy(snapshots[m])
        old = {(r['DocumentType'], str(r['DocumentItemId'])): r for r in snap['facts']['sales']}
        fresh = []
        for row in sales:
            if not str(lo) <= str(row['DocumentDate'])[:10] <= str(hi):
                continue
            r = dict(row)
            prior = old.get((r['DocumentType'], str(r['DocumentItemId'])), {})
            for field in ('QuotationNumber', 'QuotationCreatorSeller', 'SaleTypeTitle'):
                if field in prior:
                    r[field] = prior[field]
            if r['DocumentType'] == 'Sale':
                r['QuotationStatus'] = 'present' if quote_map.get(str(r['DocumentId'])) else 'missing'
            fresh.append(r)
        snap['facts']['sales'] = [r for r in snap['facts']['sales'] if str(r['DocumentDate'])[:10] < str(lo)] + fresh
        view = service.current_snapshot(snap, config, lo, hi, prev)
        aliases = view.get('crm_metadata', {}).get('seller_aliases', {})
        activity_customers = defaultdict(set)
        deals = {str(d.get('source_id')): d for d in snap.get('facts', {}).get('deals', [])}
        for activity in snap.get('facts', {}).get('activities', []):
            if activity.get('state') != 1:
                continue
            done = str(activity.get('done_at') or '')[:10]
            if not str(lo) <= done < str(hi + timedelta(days=1)):
                continue
            deal = deals.get(str(activity.get('source_id'))) or {}
            customer_ids = [str(x) for x in (deal.get('customer_ids') or []) if x not in (None, '')]
            for owner in deal.get('customer_owners') or []:
                sid = aliases.get(owner.get('seller'), owner.get('seller'))
                if sid in SELLERS and owner.get('active', True):
                    activity_customers[sid].update(customer_ids or ([str(owner['customer_id'])] if owner.get('customer_id') else []))
        docs = []
        for r in view['invoices']:
            if not str(lo) <= r['date'] <= str(hi):
                continue
            seller = r.get('repair_sales_seller') if r.get('is_repair') else r.get('seller')
            seller = aliases.get(seller, seller)
            source_lines = by_document[r['key']]
            origin_links = [link_map[str(line['DocumentItemId'])] for line in source_lines if str(line['DocumentItemId']) in link_map]
            old_return = sum(float(link['amount']) for link in origin_links if link['original_date'] and str(link['original_date'])[:10] < str(lo))
            raw_assignment = config.get('invoices', {}).get(r['key'], {})
            docs.append({k: r.get(k) for k in ('key','number','date','customer_id','customer','amount','gross','discount','tax','total_amount','is_repair','excluded','mapped','repair_reason')} | {
                'seller': seller if seller in SELLERS else None, 'other_seller': bool(seller and seller not in SELLERS),
                'channel': ('reseller' if r.get('customer_reseller') else 'consumer') if r.get('is_repair') else r.get('channel'),
                'jalali': str(source_lines[0].get('JalaliDate') or ''),
                'assignment_method': raw_assignment.get('method') or ('saved-document' if raw_assignment else 'customer-reference'),
                'old_return_amount': old_return, 'return_origins': list({str(x['original_id']) for x in origin_links if x['original_id']}),
                'old_return_tax': sum(float(link['tax']) for link in origin_links if link['original_date'] and str(link['original_date'])[:10] < str(lo)),
                'history': history_by_month[m]['customers'].get(r['customer_id'], {}),
                'fully_returned': r['key'].startswith('Sale:') and r['key'] not in history_by_month[m]['valid_sale_ids'] and not r.get('is_repair'),
                'payment_evidence': evidence.get(r['key'], []),
                'source_payments': payment_links.get(r['key'],{}).get('payments'),
                'payment_reconciliation': payment_links.get(r['key']),
            })
        targets = {sid: [t for t in config.get('targets', []) if t.get('month') == m and aliases.get(t.get('seller'), t.get('seller')) == sid] for sid in SELLERS}
        months[m] = {'month': m, 'start': str(lo), 'end_exclusive': str(hi+timedelta(days=1)), 'snapshot_at': snapshots[m].get('captured_at'), 'documents': docs,
                     'activity_customers': {sid: sorted(ids) for sid, ids in activity_customers.items()},
                     'stored_targets': {sid: sum(float(t['target']) for t in ts) if ts else None for sid,ts in targets.items()},
                     'history_start': history_by_month[m]['history_start'],
                     'header_mismatches': [{'key':'Sale:'+str(c['InvoiceId']),'field':field,'difference':float(c[field] or 0)-float(c['line_'+field] or 0)} for c in control if str(lo)<=str(c['Date'])[:10]<=str(hi) for field in ('gross','discount','tax','duty','net','addition') if (c[field] or 0)!=(c['line_'+field] or 0)],
                     'source_rows': len(fresh), 'source_documents': len(docs)}
    eligible_keys={d['key'] for v in months.values() for d in v['documents'] if d.get('seller') in SELLERS and not d['is_repair'] and not d['excluded'] and d['key'].startswith('Sale:') and not d['fully_returned']}
    coverage={status:sum(payment_links.get(key,{}).get('status')==status for key in eligible_keys) for status in ('automatic','partial','unresolved')}
    return {'version': 2, 'extracted_at': datetime.now(timezone.utc).isoformat(), 'months': months, 'calendar': calendar,
            'payment_extraction': {'settlement_rows': len(settlements), 'linked_invoice_count': len(evidence),
                                   'receipt_candidates': len(receipts), 'draft_candidates': len(drafts), 'cheque_candidates': len(cheques),
                                   'direct_invoice_tables': {k: len(v) for k,v in direct.items()},
                                   'native_semantics':semantics,'installment_rows':len(shreds),'coverage':coverage,
                                   'note': 'تخصیص رسمی و ارجاع صریح شرح اولویت دارند. تطبیق تقریبی مجاز تا ۱۰٪ با تفصیلی و ارز یکسان، حداکثر ۹۰ روز و نامزد یکتای دوطرفه جدا علامت دارد؛ تناسب مبالغ فقط در سناریو است. مانده کمتر از ۱۰ میلیون ریال با اغماض تسویه‌شده محسوب می‌شود؛ سند مالی تغییر نمی‌کند.'}}
