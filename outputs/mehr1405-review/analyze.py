import json,pathlib,collections,decimal,openpyxl,datetime,hashlib
P=pathlib.Path(__file__).parent
def read(n):return json.loads((P/n).read_text(encoding='utf-8-sig'))
E=read('extraction.json');D=read('recalculated.json');H=read('history.json');T=read('details.json');V=D['view'];C=D['config'];A=V['crm_metadata']['seller_aliases']
ids=['c6c3b5d7-b770-4529-806b-da52ec070857','a99022f1-1ad3-4483-bf26-7962571679ee','904ba223-a761-4bb4-bd15-068691c82ea2','7a084dd2-bae7-4a27-978a-54444958553c']
names=['دودل','زندی‌پور (زندی)','تقی‌پور','صادقیان'];sheets=['دودل','زندی پور','تقی پور','صادقیان']
dec=decimal.Decimal
def N(x):return dec(str(x or 0))
def key(r):return r['DocumentType']+':'+str(r['DocumentId'])
month=lambda x:'2026-09-23'<=str(x)[:10]<'2026-10-23'
lines=E['sales']; bydoc=collections.defaultdict(list)
for r in lines:bydoc[key(r)].append(r)
assert len({(r['DocumentType'],str(r['DocumentItemId'])) for r in lines})==len(lines),'duplicate rows'
inv=[r for r in V['invoices'] if month(r['date'])];ev={r['key']:r for r in inv}
assert set(bydoc)==set(ev)
for k,rs in bydoc.items():assert sum(N(r['GrossPrice'])-N(r['Discount']) for r in rs)==N(ev[k]['amount']),(k,'amount mismatch')
ind={str(r['InvoiceId']):r for r in H['independent_sales']}
for k,rs in bydoc.items():
 if k.startswith('Sale:'):
  assert sum(N(r['GrossPrice']) for r in rs)==N(ind[k.split(':')[1]]['gross'])
headers={str(r['InvoiceId']):r for r in T['sales_headers']}
head_diffs=[]
for k,rs in bydoc.items():
 if k.startswith('Sale:'):
  h=headers[k.split(':')[1]]
  for f,hf in [('GrossPrice','PriceInBaseCurrency'),('Discount','DiscountInBaseCurrency'),('Tax','TaxInBaseCurrency'),('Duty','DutyInBaseCurrency')]:
   delta=N(h[hf])-sum(N(r[f]) for r in rs)
   if delta:head_diffs.append([k,f,float(delta)])
first={str(r['customer_id']):str(r['first_valid_date'])[:10] for r in H['first_valid_observed']}
returnlinks={str(r['ReturnedInvoiceItemID']):r for r in T['returns_links']}
wb=openpyxl.load_workbook(P/'target-source.xlsx',data_only=True);wf=openpyxl.load_workbook(P/'target-source.xlsx',data_only=False)
rates={};rate_rows=[]
for sid,sheet in zip(ids,sheets):
 rates[sid]=[]
 for rn in range(4,41):
  step,threshold,rate,commission=[wb[sheet].cell(rn,col).value for col in range(1,5)]
  pct=dec('1.5') if rate=='1/5' else N(rate)
  rates[sid].append((int(step),N(threshold),pct/100))
  rate_rows.append([sid,sheet,int(step),threshold,float(pct/100),commission,f'{sheet}!A{rn}:D{rn}'])
def tier(sid,sales,factor=dec(1)):
 reached=[(st,th*factor,rt) for st,th,rt in rates[sid] if th*factor<=sales]
 step,threshold,rate=reached[-1] if reached else (0,dec(0),dec('.01'))
 return {'step':step,'threshold':float(threshold),'rate':float(rate),'commission':float((sales*rate).quantize(dec('1'),rounding=decimal.ROUND_HALF_UP))}
team=[]; docs=[]; candidates=[]; discrepancies=[];kpis=[]
for sid,name in zip(ids,names):
 normal=[r for r in inv if A.get(r.get('seller'),r.get('seller'))==sid and not r['is_repair'] and not r['excluded']]
 repair=[r for r in inv if r['is_repair'] and not r['excluded'] and A.get(r.get('repair_sales_seller'),r.get('repair_sales_seller'))==sid]
 sale=[r for r in normal if r['key'].startswith('Sale:')];ret=[r for r in normal if r['key'].startswith('Return:')]
 gross=sum(N(r['gross']) for r in sale);discount=sum(N(r['discount']) for r in sale);returns=-sum(N(r['amount']) for r in ret); eligible=gross-discount-returns
 repairs=sum(N(r['amount']) for r in repair)
 tax=sum(N(r['tax']) for r in normal)
 oldret=dec(0);unlinked=dec(0)
 for r in ret:
  for line in bydoc[r['key']]:
   link=returnlinks.get(str(line['DocumentItemId']),{});od=link.get('original_invoice_date')
   val=-(N(line['GrossPrice'])-N(line['Discount']))
   if od and str(od)[:10]<'2026-09-23':oldret+=val
   if not od:unlinked+=val
 new={r['customer_id'] for r in sale if month(first.get(r['customer_id'],'')) and N(r['amount'])>0}
 targets=[t for t in C['targets'] if t.get('month')=='1405-07' and A.get(t['seller'],t['seller'])==sid]
 stored=sum(N(t['target']) for t in targets) if targets else None
 customer_methods=collections.Counter(); method_amounts=collections.defaultdict(dec)
 for r in normal+repair:
  ass=C.get('invoices',{}).get(r['key'],{});ref=C.get('customer_references',{}).get(r['customer_id'],{})
  method=ass.get('method') or ('suggestion' if ass.get('deal_ids') else 'manual') if ass else 'customer-reference'
  historical='انتساب تأییدشده پورتال؛ تاریخ فاکتور نیازمند تطبیق'
  if r['is_repair']:method='repair-sales-saved';historical='مسئول تعمیرات تأییدشده در پورتال؛ خارج از مبنای اصلی'
  customer_methods[method]+=1;method_amounts[method]+=N(r['amount'])
  delta=next((x[2] for x in head_diffs if x[0]==r['key'] and x[1]=='Discount'),0)
  record=[name,sid,r['key'],r['number'],r['date'],r['customer_id'],r['customer'],r.get('sale_type_title') or '',r.get('channel') or '',r['gross'],r['discount'],None,r['tax'],r['total_amount'],'تعمیرات' if r['is_repair'] else 'فروش' if r['key'].startswith('Sale:') else 'برگشت',0 if r['is_repair'] else 1,method,historical,delta,first.get(r['customer_id'],''),len(bydoc[r['key']]),r.get('repair_reason') or '']
  docs.append(record)
  if r['customer_id'] in new and r in sale:candidates.append([name,sid,r['customer_id'],r['customer'],first[r['customer_id']],r['key'],r['amount'],'اولین خرید معتبر مشاهده‌شده؛ پوشش قبل از ۲۰۱۶ احراز نشده'])
  if method in ('customer-reference','customer-bulk','suggestion'):
   discrepancies.append([name,r['key'],'انتساب تاریخی',r['amount'],'نگاشت/تأیید پورتال موجود است؛ مسئول در تاریخ صدور مستقلاً احراز نشده'])
 stat={'name':name,'id':sid,'gross':float(gross),'discount':float(discount),'returns':float(returns),'eligible':float(eligible),'repairs':float(repairs),'tax':float(tax),'old_returns':float(oldret),'unlinked_returns':float(unlinked),'stored_target':float(stored) if stored is not None else None,'approved_target':None,'achievement':None,'discount_pct':float(discount/gross) if gross else None,'new_observed':len(new),'new_ids':sorted(new),'collection_pct':None,'kpi_new':None,'kpi_collection':None,'kpi_discount':None,'kpi_total':None,'simulation_total':None,'settled':None,'documents':len(normal),'sale_documents':len(sale),'return_documents':len(ret),'repair_documents':len(repair),'methods':dict(customer_methods),'method_amounts':{k:float(v) for k,v in method_amounts.items()},**tier(sid,eligible)}
 stat['with_repairs']=tier(sid,eligible+repairs)
 stat['without_old_returns']=tier(sid,eligible+oldret)
 stat['with_tax']=tier(sid,eligible+tax)
 stat['fx_295_230']=tier(sid,eligible,dec(295)/230)
 stat['fx_28pct']=tier(sid,eligible,dec('1.28'))
 team.append(stat)
 for ch in ['consumer','reseller']:
  ss=[r for r in sale if r['channel']==ch];g=sum(N(r['gross']) for r in ss);dd=sum(N(r['discount']) for r in ss)
  limit=next((t.get('discount_limit') for t in targets if t['channel']==ch),None)
  kpis.append([name,sid,'مصرف‌کننده' if ch=='consumer' else 'همکار',float(g),float(dd),float(dd/g) if g else None,limit/100 if limit is not None else None,'سقف ثبت‌شده؛ تصویب و استثناها احراز نشده','تعیین‌نشده',len({r['key'] for r in ss})])
 discrepancies.append([name,'','برگشت ماه‌های قبل',float(oldret),'در مبنای اصلی از فروش مهر کم شده؛ سناریوی حذف این کسر جداست'])
 discrepancies.append([name,'','تعمیرات تأییدشده',float(repairs),'پورتال فعلی به عملکرد می‌افزاید؛ مبنای اصلی پورسانت جدا و مشروط است'])
 discrepancies.append([name,'','نسخه تارگت',float(stored) if stored else None,'تارگت مصوب فرد احراز نشده؛ درصد تحقق و مبالغ KPI تعیین‌نشده'])
# Compare refreshed source to frozen report, on financial line fields only.
old={ (r['DocumentType'],str(r['DocumentItemId'])):r for r in E['snapshot']['facts']['sales'] if month(r['DocumentDate'])}
new={(r['DocumentType'],str(r['DocumentItemId'])):r for r in lines}
fields=['GrossPrice','Discount','Tax','Duty','NetPrice','Quantity','CommissionBrokerPartyIds']
changes=[]
for ident in old.keys()|new.keys():
 if ident not in old or ident not in new:changes.append([str(ident),'added' if ident in new else 'removed'])
 else:
  for f in fields:
   if str(old[ident].get(f))!=str(new[ident].get(f)) and not (f!='CommissionBrokerPartyIds' and N(old[ident].get(f))==N(new[ident].get(f))):changes.append([str(ident),f,str(old[ident].get(f)),str(new[ident].get(f))])
out={'team':team,'docs':docs,'new_candidates':candidates,'kpis':kpis,'rates':rate_rows,'discrepancies':discrepancies,'head_diffs':head_diffs,'snapshot_changes':changes,'snapshot_date':E['snapshot']['captured_at'],'extracted_at':D['extracted_at'],'source_rows':len(lines),'source_documents':len(inv),'duplicates':0,'history_start':E['history_coverage'][0]['first_date'],'history_count':E['history_coverage'][0]['invoice_count'],'calendar':H['calendar_check'],'commission_controls':[H['control'],H['calculation_control']],'source_hashes':{n:hashlib.sha256((P/n).read_bytes()).hexdigest() for n in ['target-source.xlsx','extraction.json','recalculated.json','details.json','history.json']}}
(P/'analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'team':team,'head_diffs':head_diffs,'snapshot_change_count':len(changes),'source_documents':len(inv),'docs_in_scope':len(docs)},ensure_ascii=False,indent=2))
