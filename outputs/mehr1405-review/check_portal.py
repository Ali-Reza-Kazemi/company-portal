import json,pathlib,hashlib,urllib.request,urllib.parse,urllib.error,http.cookiejar
class Response:
 def __init__(self,r):
  self.status_code=r.code;self.headers=r.headers;self.content=r.read();self.text=self.content.decode('utf-8',errors='replace')
class Session:
 def __init__(self):self.jar=http.cookiejar.CookieJar()
 def request(self,url,data=None,allow_redirects=True,timeout=30):
  handlers=[urllib.request.HTTPCookieProcessor(self.jar)]
  if not allow_redirects:
   class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
   handlers.append(NoRedirect())
  op=urllib.request.build_opener(*handlers)
  req=urllib.request.Request(url,data=urllib.parse.urlencode(data).encode() if data is not None else None)
  try:return Response(op.open(req,timeout=timeout))
  except urllib.error.HTTPError as error:return Response(error)
 def get(self,url,**kw):return self.request(url,**kw)
 def post(self,url,data=None,**kw):return self.request(url,data=data or {},**kw)
root=pathlib.Path(__file__).resolve().parents[2]
base='http://localhost:8085'
route='/portal-sales/commission-1405-07'
download='/api/method/saeenaria_portal.www.portal_sales_mehr_1405.download_workbook'
guest=Session()
r=guest.get(base+route,allow_redirects=False,timeout=30)
assert r.status_code in (301,302,303),('guest page',r.status_code)
assert '/login' in r.headers.get('Location','')
r=guest.get(base+download,timeout=30)
assert r.status_code in (401,403),('guest download',r.status_code)
config={}
for line in (root/'.env').read_text(encoding='utf-8-sig').splitlines():
 if '=' in line and not line.lstrip().startswith('#'):
  k,v=line.split('=',1);config[k.strip()]=v.strip().strip('\"\'')
s=Session()
login=s.post(base+'/api/method/login',data={'usr':'Administrator','pwd':config['ADMIN_PASSWORD']},timeout=30)
assert login.status_code==200,'login failed; credentials not logged'
r=s.get(base+route,timeout=30)
assert r.status_code==200,('report',r.status_code)
assert '130,229,879,213' in r.text and '2,320,109,295' in r.text
assert 'دریافت اکسل گزارش' in r.text
parent=s.get(base+'/portal-sales',timeout=30)
assert parent.status_code==200 and route in parent.text
x=s.get(base+download,timeout=30)
assert x.status_code==200 and x.content[:2]==b'PK'
expected=(root/'apps/saeenaria_portal/saeenaria_portal/sales_reports/archives/mehr-1405-commission-kpi.xlsx').read_bytes()
assert hashlib.sha256(x.content).digest()==hashlib.sha256(expected).digest()
(pathlib.Path(__file__).parent/'portal-response.html').write_text(r.text,encoding='utf-8')
print(json.dumps({'report_http':200,'parent_link':True,'guest_redirect':True,'guest_workbook_denied':True,'workbook_matches_original':True}))
s.post(base+'/api/method/logout',timeout=30)
