"""Conservative receipt allocation using Sepidar's native settlement semantics.

Type 1 = invoice, type 23 = receipt, as defined in FMK.Lookup and Sepidar's
vwPartyAccountSettlementDebitItem/CreditItem and fnInvoiceRemaining.
No amount/date-only matching, FIFO, or proportional splits of mixed tenders.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import re

TOLERANCE = Decimal('1')


def number(value):
    return Decimal(str(value or 0))


def day(value):
    return str(value or '')[:10]


def invoice_references(description):
    text = str(description or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).replace('\u200c',' ')
    result = set()
    for m in re.finditer(r'(?:فاکتور|فاكتور)(?:های|هاي|ها)?\s*(?:فروش\s*)?(?:شماره|ش\.?|#|:)?\s*([0-9]+)(?![0-9/])', text):
        if re.search(r'(?:پیش|پيش)\s*$',text[max(0,m.start()-8):m.start()]):
            continue
        result.add(str(int(m.group(1))))
        tail=text[m.end():]
        while True:
            following=re.match(r'\s*(?:و|،|,|-)\s*([0-9]+)(?![0-9/])',tail)
            if not following:break
            result.add(str(int(following.group(1))));tail=tail[following.end():]
    return result


def quotation_references(description):
    text=str(description or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).replace('\u200c',' ')
    result=set()
    for m in re.finditer(r'(?:پیش|پيش)\s*(?:فاکتور|فاكتور)(?:های|ها)?\s*(?:شماره|ش\.?|#|:)?\s*([0-9]+)(?![0-9/])',text):
        result.add(str(int(m.group(1))));tail=text[m.end():]
        while True:
            following=re.match(r'\s*(?:و|،|,|-)\s*([0-9]+)(?![0-9/])',tail)
            if not following:break
            result.add(str(int(following.group(1))));tail=tail[following.end():]
    return result


def receipt_plan(receipt, parts):
    """Only posted, same-currency, fully reconciled tender components qualify."""
    if receipt.get('State')!=2:
        return None,'سند دریافت هنوز دارای سند حسابداری نیست یا وضعیت آن قابل استفاده نیست'
    if receipt.get('DlRef') is None:
        return None,'تفصیلی پایدار دریافت مشخص نیست'
    if receipt.get('Type') in (4,32):
        return None,'دریافت تضمینی یا انتقالی، دریافت وجه این فروش فرض نمی‌شود'
    if number(receipt.get('DiscountInBaseCurrency'))!=0:
        return None,'دریافت دارای تخفیف ته‌حساب است؛ جزء غیرنقدی باید تعیین تکلیف شود'
    if number(receipt.get('Rate'))!=1:
        return None,'دریافت ارزی نیازمند کنترل تبدیل و تخصیص است'
    plan=[]
    for p in parts:
        if number(p['amount'])<=0:
            continue
        if p.get('guarantee') or p.get('state') in (8,64):
            return None,'چک تضمینی، واخواست‌شده یا مسترد در اجزای دریافت وجود دارد'
        if p['kind']=='check' and p.get('state') not in (1,2,4,16,32):
            return None,'وضعیت چک در Lookup بررسی‌شده شناخته نیست'
        try:date.fromisoformat(day(p['date']))
        except ValueError:return None,'تاریخ جزء دریافت نامعتبر است'
        plan.append(dict(p,amount=float(number(p['amount'])),date=day(p['date']),confirmed=True))
    total=sum(number(p['amount']) for p in plan)
    if abs(total-number(receipt['TotalAmountInBaseCurrency']))>TOLERANCE:
        return None,'جمع اجزای دریافت با سربرگ سند برابر نیست'
    if abs(total-number(receipt['receipt_base']))>TOLERANCE:
        return None,'مبلغ تسویه‌پذیر سند با اجزای نقد و چک برابر نیست'
    if not plan:
        return None,'اجزای نقد یا چک سند دریافت موجود نیست'
    return plan,None


def allocate(plan,amount,receipt_total):
    """Partial allocation is determinate only for one tender kind and date."""
    if abs(number(amount)-number(receipt_total))<=TOLERANCE:
        return [dict(p) for p in plan]
    signatures={(p['kind'],p['date']) for p in plan}
    if len(signatures)!=1:
        return None
    kind,when=next(iter(signatures))
    return [{'kind':kind,'date':when,'amount':float(number(amount)),'confirmed':True,
             'source_component_ids':[p.get('component_id') for p in plan]}]


def reconcile(invoices,settlements,receipts,components,usage,invoice_history,shreds=()):
    """Return verified/partial plans and an explicit unresolved queue per invoice."""
    invoice_map={str(i['InvoiceId']):i for i in invoices}
    receipts={str(r['ReceiptHeaderId']):r for r in receipts}
    part_map=defaultdict(list)
    for p in components:part_map[str(p['receipt_id'])].append(p)
    plans,receipt_errors={},{}
    for rid,r in receipts.items():
        plans[rid],receipt_errors[rid]=receipt_plan(r,part_map[rid])
    total_usage=defaultdict(Decimal)
    use_by_receipt=defaultdict(list)
    for u in usage:
        rid=str(u['CreditEntityRef']);total_usage[rid]+=number(u['amount_base']);use_by_receipt[rid].append(u)
    groups=defaultdict(list)
    for s in settlements:groups[str(s['PartyAccountSettlementID'])].append(s)
    known=defaultdict(list);issues=defaultdict(list);proofs=defaultdict(list)
    linked=defaultdict(set)
    # Keep one allocation row per native settlement item; a receipt may legally
    # fund several invoices, so deduplicating solely by receipt ID loses money.
    for gid,items in groups.items():
        debits=[r for r in items if r['DebitEntityType'] is not None]
        credits=[r for r in items if r['CreditEntityType'] is not None]
        selected={str(r['DebitEntityRef']) for r in debits if r['DebitEntityType']==1 and str(r['DebitEntityRef']) in invoice_map}
        if not selected:continue
        for iid in selected:linked[iid].add(gid)
        if not debits or not credits or abs(sum(number(r['amount_base']) for r in debits)-sum(number(r['amount_base']) for r in credits))>TOLERANCE:
            for iid in selected:issues[iid].append('جمع بدهکار و بستانکار سند تسویه برابر نیست')
            continue
        if any(r['DebitEntityType']!=1 for r in debits):
            for iid in selected:issues[iid].append('تسویه ترکیبی با بدهی غیر از فاکتور؛ تخصیص جزء دریافت مبهم است')
            continue
        if any(r['CreditEntityType']!=23 for r in credits):
            for iid in selected:issues[iid].append('تسویه دارای برگشت، اعلامیه بستانکار یا مانده غیرنقدی است')
            continue
        combined={}
        for r in debits:
            iid=str(r['DebitEntityRef'])
            if iid not in combined:combined[iid]=dict(r,amount_base=Decimal(0))
            combined[iid]['amount_base']+=number(r['amount_base'])
        debits=list(combined.values())
        all_invoices={str(r['DebitEntityRef']) for r in debits}
        if len(all_invoices)>1 and len(credits)>1:
            # A mixed many-to-many pool is indeterminate. If every allocated
            # tender has exactly the same kind/date, invoice-level timing is
            # nevertheless determined by native debit allocations, with no
            # fabricated per-receipt split.
            pool=[];pool_error=None;pool_receipts=[]
            for c in credits:
                rid=str(c['CreditEntityRef']);r=receipts.get(rid)
                if r is None or plans.get(rid) is None:
                    pool_error=receipt_errors.get(rid) or 'سند دریافت گروه تسویه قابل استفاده نیست';break
                if total_usage[rid]-number(r['receipt_base'])>TOLERANCE:
                    pool_error='تخصیص بیش از مبلغ واقعی دریافت';break
                pieces=allocate(plans[rid],c['amount_base'],r['receipt_base'])
                if pieces is None:
                    pool_error='دریافت مختلط گروه تسویه بدون تخصیص جزءبه‌جزء';break
                pool.extend(pieces);pool_receipts.append(rid)
            if not pool_error and len({(p['kind'],p['date']) for p in pool})==1:
                kind,when=pool[0]['kind'],pool[0]['date']
                for d in debits:
                    iid=str(d['DebitEntityRef'])
                    if iid not in invoice_map:continue
                    invoice=invoice_map[iid]
                    if number(invoice.get('Rate'))!=1 or any(c.get('CurrencyRef')!=invoice.get('CurrencyRef') for c in items) or any(receipts[rid].get('DlRef')!=invoice.get('party_dl') or receipts[rid].get('CurrencyRef')!=invoice.get('CurrencyRef') for rid in pool_receipts):
                        issues[iid].append('هویت یا واحد پول گروه تسویه سازگار نیست');continue
                    known[iid].append({'kind':kind,'date':when,'amount':float(number(d['amount_base'])),'confirmed':True,'receipt_ids':pool_receipts,'settlement_id':gid,'method':'native_homogeneous_pool'})
                    proofs[iid].append({'method':'native_homogeneous_pool','settlement_id':gid,'receipt_ids':pool_receipts,'amount':float(number(d['amount_base'])),'source':'تخصیص بدهکار رسمی؛ تمام دریافت‌های گروه هم‌نوع و هم‌تاریخ‌اند؛ تقسیم مبلغ بین رسیدها ادعا نشده است'})
            else:
                for iid in selected:issues[iid].append(pool_error or 'تسویه چند فاکتور با دریافت‌های چندنوعی یا چندتاریخی؛ تخصیص قطعی مشخص نیست')
            continue
        for debit in debits:
            iid=str(debit['DebitEntityRef'])
            if iid not in invoice_map:continue
            invoice=invoice_map[iid]
            if number(invoice.get('Rate'))!=1 or any(r.get('CurrencyRef')!=invoice.get('CurrencyRef') for r in items):
                issues[iid].append('واحد پول یا نرخ تسویه با فاکتور سازگار نیست');continue
            for credit in credits:
                rid=str(credit['CreditEntityRef']);r=receipts.get(rid)
                if r is None:
                    issues[iid].append('سند دریافت ارجاع‌شده پیدا نشد');continue
                if r.get('DlRef')!=invoice.get('party_dl'):
                    issues[iid].append('هویت تفصیلی دریافت با مشتری فاکتور یکسان نیست');continue
                if r.get('CurrencyRef')!=invoice.get('CurrencyRef'):
                    issues[iid].append('واحد پول دریافت و فاکتور متفاوت است');continue
                if total_usage[rid]-number(r['receipt_base'])>TOLERANCE:
                    issues[iid].append('جمع تخصیص‌های سند دریافت از مبلغ واقعی آن بیشتر است');continue
                if plans[rid] is None:
                    issues[iid].append(receipt_errors[rid]);continue
                allocated=number(debit['amount_base']) if len(credits)==1 else number(credit['amount_base'])
                pieces=allocate(plans[rid],allocated,r['receipt_base'])
                if pieces is None:
                    issues[iid].append('تخصیص بخشی از دریافت مختلط نقد/چک یا چندتاریخی مشخص نیست');continue
                for piece in pieces:
                    known[iid].append(dict(piece,receipt_id=rid,settlement_id=gid,method='native_settlement',
                         source_credit_item=credit['PartyAccountSettlementItemID']))
                proofs[iid].append({'method':'native_settlement','settlement_id':gid,'receipt_id':rid,'amount':float(allocated),
                    'source':'RPA.vwPartyAccountSettlementDebitItem / CreditItem؛ نوع ۱ فاکتور و ۲۳ دریافت در FMK.Lookup'})
    # Explicit invoice references in receipt descriptions are a second source of
    # evidence, never a guess based on equal amounts or nearby dates. Uniqueness
    # is checked against the customer's entire invoice history, not this window.
    index=defaultdict(list);quotation_index=defaultdict(set)
    for i in invoice_history:
        index[(i.get('party_dl'),str(int(i['Number'])))].append(str(i['InvoiceId']))
        if i.get('quotation_number') is not None:
            quotation_index[(i.get('party_dl'),str(int(i['quotation_number'])))].add(str(i['InvoiceId']))
    description_candidates=defaultdict(list)
    for rid,r in receipts.items():
        refs=invoice_references(r.get('Description'));quotes=quotation_references(r.get('Description'))
        if (not refs and not quotes) or len(refs)>1 or len(quotes)>1 or total_usage[rid]>0 or plans[rid] is None:continue
        resolved=[]
        if refs:resolved.append(set(index.get((r.get('DlRef'),next(iter(refs))),[])))
        if quotes:resolved.append(quotation_index.get((r.get('DlRef'),next(iter(quotes))),set()))
        if not resolved or any(len(x)!=1 for x in resolved) or len(set.union(*resolved))!=1:continue
        iid=next(iter(resolved[0]))
        if iid not in invoice_map:continue
        invoice=invoice_map[iid]
        if r.get('CurrencyRef')!=invoice.get('CurrencyRef') or number(invoice.get('Rate'))!=1:continue
        description_candidates[iid].append((rid,r,'explicit_invoice_description' if refs else 'explicit_quotation_description'))
    for iid,candidates in description_candidates.items():
        pending=sum(number(r['receipt_base']) for rid,r,method in candidates)
        already=sum(number(p['amount']) for p in known[iid])
        if known[iid] and abs(already-number(invoice_map[iid]['NetPriceInBaseCurrency']))<=TOLERANCE:
            # A formal allocation that already settles the entire invoice wins
            # over an unallocated descriptive reference; do not spend it twice.
            continue
        balance=number(invoice_map[iid]['NetPriceInBaseCurrency'])-already
        approximate_excess=pending>balance+TOLERANCE and balance>0 and pending-balance<=balance*Decimal('.10')
        if pending+already-number(invoice_map[iid]['NetPriceInBaseCurrency'])>TOLERANCE and not approximate_excess:
            issues[iid].append('دریافت‌های با ارجاع شرح، بیش از مانده فاکتورند؛ انتخاب خودکار انجام نشد');continue
        for rid,r,method in candidates:
            for p in plans[rid]:known[iid].append(dict(p,amount=float(number(p['amount'])*balance/pending) if approximate_excess else p['amount'],receipt_id=rid,method='approximate_10_percent' if approximate_excess else method))
            proofs[iid].append({'method':method,'receipt_id':rid,'amount':float(number(r['receipt_base'])),
                                'source':'شماره فاکتور یا پیش‌فاکتور صریح در شرح + پیوند پیش‌فاکتور به فاکتور در صورت نیاز + تفصیلی مشتری + یکتایی کل سابقه + دریافت بدون تخصیص دیگر'})
        if approximate_excess:
            proofs[iid].append({'method':'approximate_10_percent','amount':float(pending-balance),'source':'ارجاع صریح با اضافه دریافت حداکثر ۱۰٪؛ مبلغ واقعی حفظ و اجزا فقط در سناریو متناسب شده‌اند'})
    # User-authorized approximate scenario matching. Never reuse a receipt or
    # resolve ambiguous competing candidates by an arbitrary ordering.
    spent={str(p.get('receipt_id')) for ps in known.values() for p in ps if p.get('receipt_id')}
    candidates=defaultdict(list); reverse=defaultdict(list)
    for iid,i in invoice_map.items():
        remaining=number(i['NetPriceInBaseCurrency'])-sum(number(p['amount']) for p in known[iid])
        if remaining<=0:continue
        for rid,r in receipts.items():
            if rid in spent or total_usage[rid]>0 or not plans[rid]:continue
            if r.get('DlRef')!=i.get('party_dl') or r.get('CurrencyRef')!=i.get('CurrencyRef') or number(i.get('Rate'))!=1:continue
            # Explicit references to a different invoice must not be overridden.
            if invoice_references(r.get('Description')) or quotation_references(r.get('Description')):continue
            try:distance=abs((date.fromisoformat(day(r['Date']))-date.fromisoformat(day(i['Date']))).days)
            except (ValueError,KeyError):continue
            if distance>90 or abs(number(r['receipt_base'])-remaining)>remaining*Decimal('.10'):continue
            candidates[iid].append(rid);reverse[rid].append(iid)
    for iid,ids in candidates.items():
        if len(ids)!=1 or len(reverse[ids[0]])!=1:continue
        rid=ids[0];r=receipts[rid]
        remaining=number(invoice_map[iid]['NetPriceInBaseCurrency'])-sum(number(p['amount']) for p in known[iid])
        actual=number(r['receipt_base'])
        for p in plans[rid]:known[iid].append(dict(p,amount=float(number(p['amount'])*remaining/actual),receipt_id=rid,method='approximate_10_percent'))
        proofs[iid].append({'method':'approximate_10_percent','receipt_id':rid,'amount':float(actual),'scenario_amount':float(remaining),'difference':float(actual-remaining),'source':'تطبیق تقریبی مجاز: تفصیلی و ارز یکسان، فاصله حداکثر ۹۰ روز، اختلاف حداکثر ۱۰٪، نامزد یکتای دوطرفه؛ مبلغ اجزا فقط در سناریو متناسب شده است'})
    result={}
    for iid,invoice in invoice_map.items():
        total=number(invoice['NetPriceInBaseCurrency']);covered=sum(number(p['amount']) for p in known[iid])
        waived=Decimal(0)
        if known[iid] and 0<total-covered<Decimal('10000000'):
            waived=total-covered
            proofs[iid].append({'method':'small_balance_waiver','amount':float(waived),'source':'مانده کمتر از یک میلیون تومان طبق دستور کاربر تسویه‌شده محسوب شد؛ دریافت واقعی نیست. زمان‌بندی بخش شناخته‌شده مبنای سناریو است'})
            known[iid]=[dict(p,amount=float(number(p['amount'])*total/covered)) for p in known[iid]]
            covered=total
        reasons=list(dict.fromkeys(issues[iid]))
        if known[iid] and abs(total-covered)<=TOLERANCE:
            reasons=[]
        if not known[iid] and not reasons:reasons.append('رابطه ثبت‌شده یا ارجاع صریح و یکتای دریافت به فاکتور پیدا نشد')
        if total-covered>TOLERANCE:reasons.append('بخشی از مبلغ فاکتور فاقد دریافت قابل تخصیص است')
        if covered-total>TOLERANCE:reasons.append('مجموع دریافت‌های مرتبط از مبلغ فاکتور بیشتر است')
        complete=bool(known[iid]) and abs(total-covered)<=TOLERANCE and not reasons
        result['Sale:'+iid]={'status':'automatic' if complete else 'partial' if known[iid] else 'unresolved',
             'payments':known[iid] if complete else None,'partial_payments':known[iid],
             'covered':float(covered),'remaining':float(max(total-covered,0)), 'reasons':reasons,'proofs':proofs[iid],
             'waived_balance':float(waived),'approximate':any(p.get('method')=='approximate_10_percent' for p in proofs[iid]),
             'linked_settlement_count':len(linked[iid])}
    return result
