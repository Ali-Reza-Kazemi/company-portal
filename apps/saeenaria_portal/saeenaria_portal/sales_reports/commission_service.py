"""Private scenario inputs with revisions/audit. Sepidar is always read-only."""
import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import frappe
from filelock import FileLock

from .service import require_access, read_latest
from .commission_sources import MONTHS, SELLERS, extract, load_sepidar_customer_roster
from .commission_math import calculate, dec, WEIGHTS, DIRECT_WEIGHTS, CUSTOM_WEIGHTS
from saeenaria_portal.purchase_reports.sources import json_default


def can_edit():
    from saeenaria_portal.permissions import admin, roles, managed_domains
    u = frappe.session.user
    return u!='Guest' and (admin(u) or 'Company Director' in roles(u) or 'sales' in managed_domains(u))


def require_edit():
    require_access()
    if not can_edit():
        frappe.throw('ثبت ورودی محاسبه فقط برای مدیر مجاز فروش و مدیر شرکت ممکن است',frappe.PermissionError)


def folder():
    return Path(frappe.get_site_path('private','commission_scenarios'))


def load(name,default):
    p = folder()/(name+'.json')
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default


def write(name,value):
    root = folder();root.mkdir(parents=True,exist_ok=True)
    temporary = root/(uuid4().hex+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,default=json_default),encoding='utf-8')
    temporary.replace(root/(name+'.json'))


def tier_reference():
    return json.loads(Path(__file__).with_name('archives').joinpath('commission-tiers-14050625.json').read_text(encoding='utf-8'))


def month_value(month):
    if month not in MONTHS:
        raise ValueError('ماه باید شهریور، مهر یا آبان ۱۴۰۵ باشد')
    return month


def attach_activity_observations(source):
    """Derive unique, completed Didar activity customers read-only."""
    if not source:
        return source
    for month in MONTHS:
        month_data = source.get('months', {}).get(month) or {}
        if month_data.get('activity_customers'):
            continue
        snapshot = read_latest(month) or {}
        metadata = snapshot.get('crm_metadata') or {}
        aliases = metadata.get('seller_aliases') or {}
        engaged = {sid:set() for sid in SELLERS}
        deals = {str(d.get('source_id')): d for d in (snapshot.get('facts') or {}).get('deals', [])}
        start, end = str(month_data.get('start') or ''), str(month_data.get('end_exclusive') or '')
        for activity in (snapshot.get('facts') or {}).get('activities', []):
            if activity.get('state') != 1:
                continue
            done = str(activity.get('done_at') or '')[:10]
            if start and end and not (start <= done < end[:10]):
                continue
            deal = deals.get(str(activity.get('source_id'))) or {}
            customer_ids = [str(x) for x in (deal.get('customer_ids') or []) if x not in (None, '')]
            for owner in deal.get('customer_owners') or []:
                sid = aliases.get(owner.get('seller'), owner.get('seller'))
                if sid in SELLERS and owner.get('active', True):
                    engaged[sid].update(customer_ids or ([str(owner['customer_id'])] if owner.get('customer_id') else []))
        if any(engaged.values()):
            month_data['activity_customers'] = {sid:sorted(ids) for sid,ids in engaged.items() if ids}
    return source


def attach_sepidar_rosters(source):
    """Read the active Sepidar customer portfolio without writing a snapshot."""
    if not source:
        return source
    try:
        rosters, meta = load_sepidar_customer_roster()
    except Exception:
        return source
    for month in MONTHS:
        month_data = source.get('months', {}).get(month) or {}
        month_data['sepidar_customer_roster'] = rosters
        month_data['sepidar_customer_roster_meta'] = meta
    return source


@frappe.whitelist(methods=['GET'])
def report(month='1405-07', model='legacy'):
    require_access();month_value(month)
    if model not in ('legacy','direct','custom'):
        raise ValueError('مدل محاسبه معتبر نیست')
    source = load('source',None)
    source = attach_activity_observations(source)
    source = attach_sepidar_rosters(source)
    state = load(month,{'revision':0,'settings':{},'people':{},'documents':{},'audit':[]})
    ref = tier_reference()
    if source:
        view = calculate(source['months'][month],state,ref['rates'],SELLERS,model=model)
        overview = [{**calculate(source['months'][m],load(m,{}),ref['rates'],SELLERS,model=model)['team'],'month':m} for m in MONTHS]
        metadata = {k:v for k,v in source['months'][month].items() if k not in ('documents','activity_customers','sepidar_customer_roster')}
    else:
        view,overview,metadata = None,[],{}
    return {'view':view,'overview':overview,'metadata':metadata,'extracted_at':(source or {}).get('extracted_at'),
            'payment_extraction':(source or {}).get('payment_extraction'), 'can_edit':can_edit(),
            'manual':state,'tier_reference':ref,'sellers':SELLERS,'months':MONTHS,'model':model,
            'model_comparison':({m:{'legacy':calculate(source['months'][m],load(m,{}),ref['rates'],SELLERS,model='legacy')['team'],
                                    'direct':calculate(source['months'][m],load(m,{}),ref['rates'],SELLERS,model='direct')['team']} for m in MONTHS} if source else {})}


@frappe.whitelist(methods=['POST'])
def refresh():
    require_edit()
    root = folder();root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/'refresh.lock'),timeout=0):
        try:
            data = extract()
        except Exception:
            frappe.throw('استخراج منبع کامل نشد؛ اتصال و ساختار منبع را مدیر بررسی کند. نسخه قبلی و ورودی‌های دستی حفظ شده‌اند.')
        write('source',data)
    return {'extracted_at':data['extracted_at'],'months':{m:{'documents':v['source_documents'],'rows':v['source_rows']} for m,v in data['months'].items()},'payments':data['payment_extraction']}


def boolean(value):
    if not isinstance(value,bool):
        raise ValueError('مقدار تأیید باید بله یا خیر باشد')
    return value


def number(value,low=0,high=10**16):
    if value is None or value=='':
        return None
    v=dec(value)
    if not dec(low)<=v<=dec(high):
        raise ValueError('عدد خارج از محدوده مجاز')
    return float(v)


def clean_person(p):
    allowed={'target','target_confirmed','rates_confirmed','tiers','base_commission_override','target_commission_override',
             'new_sales_override','dormant_sales_override','crm_audited','crm_valid','actual_settlement','score_overrides','note'}
    if not isinstance(p,dict) or set(p)-allowed:
        raise ValueError('فیلد ورودی کارشناس معتبر نیست')
    r={}
    for k,v in p.items():
        if k in ('target_confirmed','rates_confirmed'):
            r[k]=boolean(v)
        elif k=='tiers':
            if not isinstance(v,list) or not 1<=len(v)<=60:
                raise ValueError('جدول پله باید بین یک تا شصت ردیف داشته باشد')
            r[k]=[]
            for entry in v:
                if not isinstance(entry,dict) or set(entry)!={'step','threshold','rate'}:
                    raise ValueError('هر پله شامل step، threshold و rate است')
                row={f:number(entry[f],0,1 if f=='rate' else 10**16) for f in entry}
                if any(x is None for x in row.values()) or row['step']!=int(row['step']):
                    raise ValueError('پله و آستانه و نرخ باید کامل و معتبر باشند')
                r[k].append(row)
            if r[k][0]['threshold']!=0 or any(a['threshold']>=b['threshold'] for a,b in zip(r[k],r[k][1:])):
                raise ValueError('آستانه‌ها باید از صفر به ترتیب صعودی و بدون تکرار باشند')
        elif k=='score_overrides':
            if not isinstance(v,dict) or set(v)-(set(WEIGHTS)|set(DIRECT_WEIGHTS)|set(CUSTOM_WEIGHTS)):
                raise ValueError('نام شاخص دستی معتبر نیست')
            r[k]={f:number(x,-50 if f.startswith('discount_') or f=='payment' else 0,100) for f,x in v.items() if x not in (None,'')}
        elif k=='note':
            r[k]=str(v).strip()[:2000]
        else:
            r[k]=number(v)
    if r.get('target_confirmed') and (r.get('target') is None or r['target']<=0):
        raise ValueError('تارگت تأییدشده باید مثبت باشد')
    if r.get('crm_valid') is not None and (r.get('crm_audited') is None or r['crm_valid']>r['crm_audited']):
        raise ValueError('پرونده منضبط نمی‌تواند از پرونده بررسی‌شده بیشتر باشد')
    if any(r.get(f) is not None and r[f]!=int(r[f]) for f in ('crm_valid','crm_audited')):
        raise ValueError('تعداد پرونده باید عدد صحیح باشد')
    return r


def clean_weights(value):
    if value in (None,''):
        return None
    if not isinstance(value,dict) or set(value)!=set(CUSTOM_WEIGHTS):
        raise ValueError('وزن‌های مدل جدید باید دقیقاً شامل هفت شاخص جدول پروپوزال باشد')
    result={k:number(v,0,100) for k,v in value.items()}
    if abs(sum(result.values())-100)>0.0001:
        raise ValueError('جمع وزن‌های مدل جدید باید دقیقاً ۱۰۰ درصد باشد')
    return result


def clean_document(p):
    if not isinstance(p,dict) or set(p)-{'seller','channel','excluded','payments','payment_exception','discount_exception','note'}:
        raise ValueError('فیلد سند معتبر نیست')
    r={}
    for k,v in p.items():
        if k=='seller':
            if v not in (*SELLERS,None,''):
                raise ValueError('کارشناس خارج از دامنه')
            r[k]=v or None
        elif k=='channel':
            if v not in ('consumer','reseller',None,''):
                raise ValueError('نوع مشتری معتبر نیست')
            r[k]=v or None
        elif k=='excluded':
            r[k]=boolean(v)
        elif k.endswith('_exception'):
            if v not in ('unknown','sales_request','management'):
                raise ValueError('منشأ استثنا معتبر نیست')
            r[k]=v
        elif k=='payments':
            if v is None:
                r[k]=None;continue
            if not isinstance(v,list) or not 1<=len(v)<=30:
                raise ValueError('حداقل یک جزء دریافت و حداکثر سی جزء وارد کنید')
            r[k]=[]
            for payment in v:
                if not isinstance(payment,dict) or set(payment)!={'kind','date','amount','confirmed'} or payment['kind'] not in ('cash','check'):
                    raise ValueError('هر دریافت باید نوع، مبلغ، تاریخ و تأیید داشته باشد')
                when=date.fromisoformat(payment['date'])
                if not date(2000,1,1)<=when<=date(2100,1,1):
                    raise ValueError('تاریخ دریافت خارج از محدوده است')
                amount=number(payment['amount'])
                if amount is None or amount<=0:
                    raise ValueError('مبلغ هر دریافت باید مثبت باشد')
                r[k].append({'kind':payment['kind'],'date':when.isoformat(),'amount':amount,'confirmed':boolean(payment['confirmed'])})
        else:
            r[k]=str(v).strip()[:2000]
    return r


@frappe.whitelist(methods=['POST'])
def save(month,scope,key,payload,revision):
    require_edit();month_value(month)
    source=load('source',None)
    if not source:
        raise ValueError('ابتدا داده منبع را دریافت کنید')
    if isinstance(payload,str):
        if len(payload)>100_000:
            raise ValueError('ورودی بیش از حد بزرگ است')
        payload=json.loads(payload)
    if not isinstance(payload,dict) or not str(payload.get('note','')).strip():
        raise ValueError('دلیل و مرجع ورودی دستی الزامی است')
    if scope=='person':
        if key not in SELLERS:
            raise ValueError('کارشناس خارج از دامنه')
        cleaned=clean_person(payload);section='people'
    elif scope=='document':
        allowed={d['key'] for d in source['months'][month]['documents'] if not d.get('other_seller') or d.get('seller') in SELLERS}
        if key not in allowed:
            raise ValueError('سند خارج از دامنه ماه و کارشناسان است')
        cleaned=clean_document(payload);section='documents'
    elif scope=='settings':
        if set(payload)-{'include_repairs','include_tax','deduct_old_returns','rules_confirmed','history_confirmed','scope_confirmed','kpi_weights','kpi_downside','kpi_upside','kpi_impact','note'}:
            raise ValueError('قاعده نامعتبر')
        cleaned={k:boolean(v) if k not in ('note','kpi_weights','kpi_downside','kpi_upside','kpi_impact') else clean_weights(v) if k=='kpi_weights' else number(v,0,100) if k in ('kpi_downside','kpi_upside','kpi_impact') else str(v).strip()[:2000] for k,v in payload.items()};section='settings'
    else:
        raise ValueError('دامنه ذخیره نامعتبر است')
    root=folder();root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/(month+'.lock')),timeout=10):
        state=load(month,{'revision':0,'settings':{},'people':{},'documents':{},'audit':[]})
        if int(revision)!=state.get('revision',0):
            raise ValueError('ورودی هم‌زمان تغییر کرده؛ صفحه را تازه‌سازی و دوباره بررسی کنید')
        previous=state.get(section,{}) if scope=='settings' else state.get(section,{}).get(key)
        if scope=='settings':
            state[section]=cleaned
        else:
            state.setdefault(section,{})[key]=cleaned
        state['revision']=state.get('revision',0)+1
        state.setdefault('audit',[]).append({'revision':state['revision'],'scope':scope,'key':key,'previous':previous,
                'replacement':cleaned,'by':frappe.session.user,'at':str(frappe.utils.now_datetime())})
        write(month,state)
    return {'revision':state['revision']}


@frappe.whitelist(methods=['POST'])
def reset_document(month,key,revision,note):
    require_edit();month_value(month)
    if not str(note).strip():
        raise ValueError('دلیل بازگرداندن به منبع لازم است')
    root=folder();root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/(month+'.lock')),timeout=10):
        state=load(month,{'revision':0})
        if int(revision)!=state.get('revision',0):
            raise ValueError('نسخه ورودی تغییر کرده؛ صفحه را تازه‌سازی کنید')
        previous=state.get('documents',{}).pop(key,None)
        state['revision']=state.get('revision',0)+1
        state.setdefault('audit',[]).append({'revision':state['revision'],'scope':'reset_document','key':key,'previous':previous,'note':str(note)[:2000],
                                           'by':frappe.session.user,'at':str(frappe.utils.now_datetime())})
        write(month,state)
    return {'revision':state['revision']}
