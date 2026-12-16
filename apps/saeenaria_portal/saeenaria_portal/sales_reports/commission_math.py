"""Pure, auditable simulation math. Missing values never become earned zeroes."""
from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

WEIGHTS = {'discount_consumer':10, 'discount_reseller':10, 'payment':25,
           'new_sales':15, 'dormant_sales':10, 'consumer_sales':10, 'crm':10, 'above_target':10}
DIRECT_WEIGHTS = {'discount_consumer':20, 'discount_reseller':20, 'payment':30,
                  'new_sales':5, 'dormant_sales':5, 'consumer_sales':3, 'crm':2, 'above_target':15}
CUSTOM_WEIGHTS = {'discount_combined':25, 'payment':25, 'new_sales':9, 'dormant_sales':6,
                  'consumer_sales':5, 'crm':5, 'above_target':25}
PREVIOUS_CUSTOM_WEIGHTS = {'discount_combined':30, 'payment':30, 'new_sales':5, 'dormant_sales':5,
                           'consumer_sales':3, 'crm':2, 'above_target':25}
CUSTOM_DEFAULT_DOWNSIDE = 10
CUSTOM_DEFAULT_UPSIDE = 10
LABELS = {'discount_consumer':'تخفیف مشتری نهایی','discount_reseller':'تخفیف همکار',
          'discount_combined':'میانگین تخفیف مشتری نهایی و همکار',
          'payment':'شرایط دریافت وجه','new_sales':'فروش مشتری جدید','dormant_sales':'فروش مشتری راکد',
          'consumer_sales':'فروش مشتری نهایی','crm':'انضباط CRM','above_target':'عبور از تارگت'}


def dec(value):
    value = Decimal(str(value))
    if not value.is_finite():
        raise ValueError('عدد نامعتبر')
    return value


def rial(value):
    return int(dec(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def bounded(value, low=0, high=100):
    return max(dec(low), min(dec(high), dec(value)))


def pick_tier(sales, tiers):
    selected = [r for r in tiers if dec(r['threshold']) <= dec(sales)]
    return max(selected, key=lambda r: dec(r['threshold'])) if selected else None


def target_at_two_percent(tiers):
    """The user identified the Excel 2% row as the individual monthly target."""
    candidates=[r for r in tiers if dec(r['rate'])==Decimal('.02') and dec(r['threshold'])>0]
    return candidates[0] if len(candidates)==1 else None


def effective_score(result):
    # A numerical scenario is possible even when responsibility for an exception
    # is unknown. This is explicitly provisional, never a factual accusation or
    # an approved deduction. An explicit management exception remains unresolved.
    if result.get('score') is not None:
        return result['score']
    if result.get('exception_origin_unknown'):
        return result.get('raw_score')
    return None


def progress(actual, target):
    return float(bounded(dec(actual)/dec(target)*100)) if target is not None and dec(target)>0 else None


def payment_score(invoice, plan, exception='unknown'):
    """Cash within seven days has zero financing delay. Cheques retain due dates."""
    total = dec(invoice['total_amount'])
    if total == 0:
        return {'score':None,'not_applicable':True,'reason':'مبلغ قابل دریافت صفر است؛ شاخص شرایط دریافت برای این فاکتور قابل اعمال نیست و ورود دریافت لازم ندارد'}
    if total < 0:
        return {'score':None,'reason':'مبلغ قابل دریافت مثبت نیست'}
    if plan is None:
        return {'score':None,'reason':'شرایط دریافت وجه تأییدشده موجود نیست'}
    if not plan or any(not p.get('confirmed') for p in plan):
        return {'score':None,'reason':'تمام اجزای پرداخت باید تأیید شوند'}
    if abs(sum(dec(p['amount']) for p in plan)-total)>1:
        return {'score':None,'reason':'جمع برنامه دریافت با مبلغ فاکتور برابر نیست'}
    issued = date.fromisoformat(invoice['date'])
    cash, delay, cheques, late_part = Decimal(0), Decimal(0), [], Decimal(0)
    for p in plan:
        amount = dec(p['amount'])
        days = (date.fromisoformat(p['date'])-issued).days
        if p['kind']=='cash' and days<=7:
            cash += amount
            effective = 0
        else:
            effective = max(days,0)
        if p['kind']=='check':
            if days<0:
                return {'score':None,'reason':'سررسید چک پیش از صدور است؛ وصول واقعی یا تاریخ آن باید بررسی شود'}
            # A same-day cheque is still not verified cash. It cannot earn the
            # full-cash maximum merely by having zero nominal financing days.
            effective = max(effective,1)
            cheques.append(days)
        if effective>30:
            late_part += amount
        delay += amount*effective/total
    outside = cash/total<Decimal('.5') or len(cheques)>2 or any(d>60 for d in cheques) or late_part/total>Decimal('.25')
    if outside:
        if exception=='management':
            return {'score':None,'reason':'تصمیم مستقل مدیریت؛ سهم شاخص نیازمند تعیین تکلیف، وزن جابه‌جا نشده است'}
        if exception!='sales_request':
            return {'score':None,'raw_score':-50.0,'exception_origin_unknown':True,
                    'reason':'نمره خام مشروط: خارج از حدود دریافت؛ منشأ استثنا مشخص نشده است','cash_pct':float(cash/total*100),'average_days':float(delay)}
        return {'score':-50.0,'reason':'شرایط خارج از حدود به درخواست کارشناس','cash_pct':float(cash/total*100),'average_days':float(delay)}
    return {'score':float(bounded(100*(1-delay/Decimal('22.5')))), 'reason':'برنامه دریافت تأییدشده',
            'cash_pct':float(cash/total*100),'average_days':float(delay)}


def discount_score(invoice, exception='unknown'):
    gross = dec(invoice['gross'])
    if gross<=0 or invoice.get('channel') not in ('consumer','reseller'):
        return {'score':None,'reason':'نوع مشتری یا ناخالص معتبر نیست'}
    pct = dec(invoice['discount'])/gross*100
    cap, slope = (10,10) if invoice['channel']=='consumer' else (20,5)
    if pct<0:
        return {'score':None,'reason':'تخفیف منفی نیازمند بررسی است'}
    if pct>cap:
        if exception=='management':
            return {'score':None,'reason':'استثنای مستقل مدیریت؛ نیازمند تعیین تکلیف'}
        if exception!='sales_request':
            return {'score':None,'raw_score':float(bounded(100-slope*pct,-50,100)),
                    'discount_pct':float(pct),'exception_origin_unknown':True,
                    'reason':'نمره خام مشروط: تخفیف بیش از سقف؛ منشأ استثنا مشخص نیست'}
    return {'score':float(bounded(100-slope*pct,-50,100)),'reason':'قاعده پیشنهادی تخفیف','discount_pct':float(pct)}


def weighted(records):
    if not records:
        return None
    if any(score is None for score,weight in records):
        return None
    denominator = sum(dec(weight) for score,weight in records)
    return float(sum(dec(score)*dec(weight) for score,weight in records)/denominator) if denominator>0 else None


def calculate(source, manual, tier_reference, sellers, model='legacy'):
    settings = manual.get('settings', {})
    configured_weights = settings.get('kpi_weights')
    # The former custom defaults were a proposal baseline, not a separately
    # approved model.  Migrate that exact baseline to the manager-approved
    # weights while preserving any genuinely user-defined weighting.
    if model == 'custom' and configured_weights and all(dec(configured_weights.get(k, -1)) == dec(v) for k,v in PREVIOUS_CUSTOM_WEIGHTS.items()):
        configured_weights = None
    weights = (configured_weights or CUSTOM_WEIGHTS) if model == 'custom' else DIRECT_WEIGHTS if model == 'direct' else WEIGHTS
    people = manual.get('people', {})
    overrides = manual.get('documents', {})
    docs = []
    for original in source['documents']:
        d = deepcopy(original)
        ov = overrides.get(d['key'], {})
        for field in ('seller','channel','excluded'):
            if field in ov:
                d[field] = ov[field]
        d['manual'] = bool(ov)
        d['manual_note'] = ov.get('note','')
        # A saved assignment or an explicitly unknown manual plan must not mask
        # a subsequently resolved source plan. Known manual plans retain priority.
        d['payments'] = ov.get('payments') if ov.get('payments') is not None else d.get('source_payments')
        d['payment_origin'] = 'manual' if ov.get('payments') is not None else 'source' if d.get('source_payments') is not None else 'missing'
        d['payment_exception'] = ov.get('payment_exception','unknown')
        d['discount_exception'] = ov.get('discount_exception','unknown')
        is_sale = d['key'].startswith('Sale:')
        d['eligible'] = not d['excluded'] and (not d['is_repair'] or settings.get('include_repairs',False))
        amount = dec(d['amount'])
        if settings.get('include_tax',False):
            amount += dec(d['tax'])
        if not settings.get('deduct_old_returns',True) and not is_sale:
            amount += dec(d.get('old_return_amount',0))
            if settings.get('include_tax',False):
                amount += dec(d.get('old_return_tax',0))
        d['commission_base'] = float(amount) if d['eligible'] else 0
        if is_sale and d['eligible'] and not d.get('fully_returned'):
            d['payment_result'] = payment_score(d,d['payments'],d['payment_exception'])
            d['discount_result'] = discount_score(d,d['discount_exception'])
        else:
            d['payment_result'] = {'score':None,'reason':'سند خارج از فاکتورهای مشمول این شاخص'}
            d['discount_result'] = {'score':None,'reason':'سند خارج از فاکتورهای مشمول این شاخص'}
        docs.append(d)
    summaries = []
    for sid,name in sellers.items():
        p = people.get(sid,{})
        own = [d for d in docs if d.get('seller')==sid and not d['excluded']]
        included = [d for d in own if d['eligible']]
        sales = [d for d in included if d['key'].startswith('Sale:') and not d.get('fully_returned')]
        # Monitoring-only relationship metric.  The numerator is a unique
        # customer with at least one valid completed Didar activity linked to
        # that customer during the month.  It must never fall back to invoice
        # counts.  The denominator is supplied only by a verified Sepidar
        # customer roster.
        engaged = (source.get('activity_customers') or {}).get(sid) or []
        roster = (source.get('sepidar_customer_roster') or {}).get(sid)
        engaged_customers = {str(x) for x in engaged if x not in (None, '')}
        assigned_customers = len({str(x) for x in roster if x not in (None, '')}) if isinstance(roster, (list, tuple, set)) else None
        customer_engagement = {
            'name': 'نرخ پوشش ارتباط با مشتریان',
            'assigned_customers': assigned_customers,
            'engaged_customers': len(engaged_customers),
            'rate': float(len(engaged_customers) / assigned_customers * 100) if assigned_customers else None,
            'weight': 0,
            'status': 'calculated' if assigned_customers else 'missing_sepidar_customer_roster',
        }
        amount = sum(dec(d['commission_base']) for d in included)
        tiers = p.get('tiers') or tier_reference[sid]
        tier = pick_tier(amount,tiers)
        base = rial(amount*dec(tier['rate'])) if tier and amount>=0 else None
        if p.get('base_commission_override') is not None:
            base = rial(p['base_commission_override'])
        reference_target=target_at_two_percent(tier_reference[sid])
        target = p.get('target') if p.get('target_confirmed') else reference_target['threshold'] if reference_target else None
        target_source = 'manual' if p.get('target_confirmed') else 'excel_2_percent' if reference_target else 'missing'
        target_tier = pick_tier(target,tiers) if target is not None else None
        target_commission = rial(dec(target)*dec(target_tier['rate'])) if target_tier and dec(target)>0 else None
        if target is not None and p.get('target_commission_override') is not None:
            target_commission = rial(p['target_commission_override'])
        new, dormant, consumer = Decimal(0), Decimal(0), Decimal(0)
        for d in included:
            if d.get('channel')=='consumer':
                consumer += dec(d['commission_base'])
            history = d.get('history',{})
            if history.get('first') and history['first']>=source['start']:
                new += dec(d['commission_base'])
            previous, first_month = history.get('last_before'), history.get('first_month')
            if previous and first_month and (date.fromisoformat(first_month)-date.fromisoformat(previous)).days>=180:
                dormant += dec(d['commission_base'])
        observed_new, observed_dormant = float(new), float(dormant)
        if p.get('new_sales_override') is not None:
            new = dec(p['new_sales_override'])
        if p.get('dormant_sales_override') is not None:
            dormant = dec(p['dormant_sales_override'])
        scores = {k:None for k in weights}
        details = {}
        channel_scores = {}
        for channel in ('consumer','reseller'):
            channel_sales = [d for d in sales if d.get('channel')==channel]
            channel_scores[channel] = weighted([(effective_score(d['discount_result']),d['gross']) for d in channel_sales])
            gross = sum(dec(d['gross']) for d in channel_sales)
            details['discount_'+channel] = {'gross':float(gross),'discount':float(sum(dec(d['discount']) for d in channel_sales)),
                 'percent':float(sum(dec(d['discount']) for d in channel_sales)/gross*100) if gross>0 else None,
                 'missing':sum(effective_score(d['discount_result']) is None for d in channel_sales),'count':len(channel_sales),
                 'needs_review':sum(bool(d['discount_result'].get('exception_origin_unknown')) for d in channel_sales)}
        if model == 'custom':
            discount_records=[(effective_score(d['discount_result']),d['gross']) for d in sales if d.get('channel') in ('consumer','reseller')]
            scores['discount_combined'] = weighted(discount_records)
        else:
            scores['discount_consumer'] = channel_scores['consumer']
            scores['discount_reseller'] = channel_scores['reseller']
        scores['payment'] = weighted([(effective_score(d['payment_result']),d['total_amount']) for d in sales if not d['payment_result'].get('not_applicable')])
        if target is not None and dec(target)>0:
            history_available=all(bool(d.get('history')) for d in sales if not d.get('is_repair'))
            if history_available or p.get('new_sales_override') is not None:
                scores['new_sales'] = progress(new,dec(target)*Decimal('.10'))
            if history_available or p.get('dormant_sales_override') is not None:
                scores['dormant_sales'] = progress(dormant,dec(target)*Decimal('.05'))
            scores['consumer_sales'] = progress(consumer,dec(target)*Decimal('.70'))
            scores['above_target'] = 100.0 if amount>dec(target) else 0.0
        audited, valid = p.get('crm_audited'), p.get('crm_valid')
        if audited is not None and valid is not None and dec(audited)>0:
            scores['crm'] = progress(dec(valid)/dec(audited),Decimal('.95'))
        for field,value in p.get('score_overrides',{}).items():
            if value is not None:
                scores[field] = float(value)
        complete = all(v is not None for v in scores.values())
        score = float(bounded(sum(dec(scores[k])*dec(weights[k])/100 for k in weights))) if complete else None
        known = sum(dec(value)*dec(weights[k])/100 for k,value in scores.items() if value is not None)
        legacy_bonus = rial(dec(target_commission)*Decimal('.10')*dec(score)/100) if target_commission is not None and score is not None else None
        if model == 'custom':
            # The new model pays a configurable floor at KPI=0 and a
            # configurable uplift at KPI=100.  Defaults are 90% and 110% of
            # the ordinary tiered commission respectively.
            s = manual.get('settings', {})
            downside = dec(s.get('kpi_downside', CUSTOM_DEFAULT_DOWNSIDE))
            upside = dec(s.get('kpi_upside', CUSTOM_DEFAULT_UPSIDE))
            multiplier = Decimal(1) - downside/Decimal(100) + (downside+upside)/Decimal(100) * dec(score)/Decimal(100)
            direct_total = rial(dec(base) * multiplier) if base is not None and score is not None else None
        else:
            direct_total = rial(dec(base)*dec(score)/100) if base is not None and score is not None else None
        bonus = legacy_bonus if model == 'legacy' else (direct_total-base if direct_total is not None and base is not None else None)
        total = base+bonus if model == 'legacy' and base is not None and bonus is not None else direct_total if model in ('direct','custom') else None
        warnings = []
        approximate_count=sum(bool((d.get('payment_reconciliation') or {}).get('approximate')) for d in sales)
        waived_count=sum(bool((d.get('payment_reconciliation') or {}).get('waived_balance')) for d in sales)
        if approximate_count:warnings.append(f'{approximate_count} فاکتور با تطبیق تقریبی مجاز تا ۱۰٪؛ مبلغ و زمان‌بندی برای شبیه‌سازی است')
        if waived_count:warnings.append(f'{waived_count} فاکتور با اغماض مانده کمتر از یک میلیون تومان تسویه‌شده محسوب شده است')
        if not p.get('rates_confirmed'):
            warnings.append('اعتبار نسخه پله و قاعده تسویه این ماه تأیید نشده است')
        if source['month']=='1405-06' and not p.get('rates_confirmed'):
            warnings.append('عنوان جدول از ۲۵ شهریور است؛ به کل شهریور بدون تأیید تسری داده نشده است')
        if target is None:
            warnings.append('تارگت مصوب فرد وارد و تأیید نشده است')
        if not settings.get('rules_confirmed'):
            warnings.append('مبنای تعمیرات، مالیات و برگشت ماه قبل مشروط است')
        if not settings.get('scope_confirmed'):
            warnings.append('پوشش انتساب تاریخی و اسناد بی‌انتساب نیازمند بررسی است')
        if not settings.get('history_confirmed'):
            warnings.append('سابقه خرید مشاهده‌شده است؛ کامل بودن آن تأیید نشده است')
        if source.get('header_mismatches'):
            warnings.append('اختلاف سربرگ و ردیف در منبع ماه وجود دارد؛ جزئیات باید مالی بررسی شود')
        exception_reviews=sum(bool(d['payment_result'].get('exception_origin_unknown') or d['discount_result'].get('exception_origin_unknown')) for d in sales)
        if exception_reviews:
            warnings.append(f'{exception_reviews} فاکتور دارای نمره خام استثنا است؛ مسئولیت درخواست کارشناس یا تصمیم مدیریت احراز نشده و جریمه قطعی نیست')
        if any(d.get('channel') not in ('consumer','reseller') for d in sales):
            warnings.append('نوع مشتری بعضی فاکتورها مشخص نیست')
            required_discount = 'discount_combined' if model == 'custom' else 'discount_consumer'
            required_discount_2 = None if model == 'custom' else 'discount_reseller'
            needed = [required_discount, 'consumer_sales'] + ([required_discount_2] if required_discount_2 else [])
            if not all(k in p.get('score_overrides',{}) for k in needed):
                for k in needed:
                    scores[k]=None
                score=bonus=legacy_bonus=direct_total=total=None
                complete=False
        summaries.append({'seller':sid,'name':name,'gross':float(sum(dec(d['gross']) for d in included if d['key'].startswith('Sale:'))),
            'discount':float(sum(dec(d['discount']) for d in included if d['key'].startswith('Sale:'))),
            'returns':float(-sum(dec(d['amount']) for d in included if d['key'].startswith('Return:'))),
            'repairs':float(sum(dec(d['amount']) for d in own if d['is_repair'])),
            'eligible_sales':float(amount),'tier':tier,'base_commission':base,'target':target,'stored_target':source['stored_targets'].get(sid),
            'target_source':target_source,'target_reference_step':reference_target['step'] if reference_target else None,
            'target_commission':target_commission,'achievement':float(amount/dec(target)*100) if target and dec(target)>0 else None,
            'new_sales':float(new),'dormant_sales':float(dormant),'observed_new_sales':observed_new,'observed_dormant_sales':observed_dormant,
            'consumer_sales':float(consumer),'scores':scores,'score':score,'known_weighted_points':float(known),
            'customer_engagement':customer_engagement,
            'score_sources':{k:('manual_score' if k in p.get('score_overrides',{}) else 'manual_amount' if k=='new_sales' and p.get('new_sales_override') is not None or k=='dormant_sales' and p.get('dormant_sales_override') is not None else 'conditional_auto' if k=='payment' and any(d['payment_result'].get('exception_origin_unknown') for d in sales) or k.startswith('discount_') and any(d['discount_result'].get('exception_origin_unknown') for d in sales if d.get('channel')==k.removeprefix('discount_')) else 'calculated') for k in weights},
            'base_source':'manual' if p.get('base_commission_override') is not None else 'tier',
            'target_commission_source':'manual' if p.get('target_commission_override') is not None else 'tier',
            'model':model,'model_label':'اثر مستقیم قابل تنظیم از کف تا سقف روی پورسانت پایه' if model=='custom' else 'اثر مستقیم کامل روی پورسانت پایه' if model=='direct' else 'روش قبلی با پاداش جداگانه',
            'kpi_downside':float(manual.get('settings',{}).get('kpi_downside',CUSTOM_DEFAULT_DOWNSIDE)) if model=='custom' else None,
            'kpi_upside':float(manual.get('settings',{}).get('kpi_upside',CUSTOM_DEFAULT_UPSIDE)) if model=='custom' else None,
            'kpi_bonus':bonus,'direct_effect':direct_total-base if direct_total is not None and base is not None else None,
            'payable_commission':total,'combined':total,'complete':complete and total is not None,'conditional':bool(warnings),
            'warnings':warnings,'missing_kpis':[LABELS[k] for k,v in scores.items() if v is None],
            'payment_missing':sum(effective_score(d['payment_result']) is None and not d['payment_result'].get('not_applicable') for d in sales),'payment_total':sum(not d['payment_result'].get('not_applicable') for d in sales),
            'payment_automatic':sum(d.get('payment_origin')=='source' and effective_score(d['payment_result']) is not None for d in sales),
            'exception_reviews':exception_reviews,
            'discount_details':details,'actual_settlement':p.get('actual_settlement'),
            'settlement_difference':float(dec(p['actual_settlement'])-base) if p.get('actual_settlement') is not None and base is not None else None})
    visible = [d for d in docs if d.get('seller') in sellers or not d.get('other_seller')]
    queue=[]
    for d in visible:
        if not d.get('eligible') or not d['key'].startswith('Sale:') or d.get('fully_returned') or d.get('seller') not in sellers:
            continue
        reasons=[]
        if effective_score(d['payment_result']) is None and not d['payment_result'].get('not_applicable'):
            reasons += [d['payment_result']['reason']] if d.get('payments') is not None else ((d.get('payment_reconciliation') or {}).get('reasons',[]) or [d['payment_result']['reason']])
        if d.get('channel') not in ('consumer','reseller'):
            reasons.append('نوع مشتری نامشخص است')
        # Missing customer history is a calculation limitation for the new and
        # dormant-customer KPIs, not an actionable document correction.  It is
        # reported in the seller warnings/score completeness, but must not put
        # an otherwise completed invoice back into the unresolved work queue.
        if reasons:
            queue.append({'key':d['key'],'seller':d['seller'],'number':d.get('number',d['key']),'customer':d.get('customer',''),
                          'remaining':(d.get('payment_reconciliation') or {}).get('remaining'),
                          'reasons':list(dict.fromkeys(reasons))})
    return {'month':source['month'],'summaries':summaries,'documents':visible,'weights':weights,'labels':LABELS,'unresolved_queue':queue,
            'unassigned':sum(not d.get('seller') and not d['excluded'] and not d['is_repair'] for d in visible),
            'team':{'eligible_sales':sum(r['eligible_sales'] for r in summaries),
                    'base_commission':sum(r['base_commission'] for r in summaries) if all(r['base_commission'] is not None for r in summaries) else None,
                    'kpi_bonus':sum(r['kpi_bonus'] for r in summaries) if all(r['kpi_bonus'] is not None for r in summaries) else None,
                    'combined':sum(r['combined'] for r in summaries) if all(r['combined'] is not None for r in summaries) else None}}
