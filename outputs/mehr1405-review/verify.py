import json,pathlib,openpyxl,zipfile,runpy,xml.etree.ElementTree as ET,decimal
P=pathlib.Path(__file__).parent;a=json.loads((P/'analysis.json').read_text(encoding='utf-8'));file=P/'Mehr-1405-Commission-KPI.xlsx'
f=openpyxl.load_workbook(file,data_only=False);v=openpyxl.load_workbook(file,data_only=True)
assert len(v.sheetnames)==6
assert v['خلاصه']['C13'].value==130229879213
assert v['خلاصه']['H13'].value==2320109295
assert v['خلاصه']['J13'].value==11
for i,t in enumerate(a['team']):
 r=i+9
 assert v['خلاصه'][f'C{r}'].value==t['eligible']
 assert v['خلاصه'][f'H{r}'].value==t['commission']
 assert v['خلاصه'][f'J{r}'].value==t['new_observed']
 assert v['خلاصه'][f'D{r}'].value=='تأییدنشده'
 assert v['خلاصه'][f'Q{r}'].value=='تعیین‌نشده'
raw=v['ریز اسناد'];keys=[raw.cell(r,4).value for r in range(8,207)]
assert len(keys)==199 and len(set(keys))==199
assert sum(decimal.Decimal(str(raw.cell(r,13).value))*decimal.Decimal(str(raw.cell(r,17).value)) for r in range(8,207))==decimal.Decimal('130229879213')
for s in v:
 assert s.sheet_view.rightToLeft
 for row in s:
  for c in row:assert c.data_type!='e',(s.title,c.coordinate,c.value)
assert f.calculation.calcMode=='autoNoTable' and f.calculation.iterate and f.calculation.iterateCount==100
assert json.loads((P/'style-check.json').read_text(encoding='utf-8-sig'))['pass']
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
with zipfile.ZipFile(file) as z:
 tool=runpy.run_path('C:/Users/alireza.ARIA/.codex/plugins/cache/openai-primary-runtime/spreadsheets/26.1201.11735/skills/spreadsheets/container_tools/print_layout.py')['print_parts']
 changes=tool(z,outputs=['خلاصه'],inputs=['محاسبات','ریز اسناد','جزئیات KPI','جدول پله‌ها'],supports=['مغایرت‌ها'])
 for name,data in changes.items():
  actual=ET.fromstring(z.read(name));expected=ET.fromstring(data)
  if name=='xl/workbook.xml':
   # The bundled tool reinserts print names in a different order each run.
   # Name ordering is immaterial; compare each scoped print definition exactly.
   for root in [actual,expected]:
    n=root.find('s:definedNames',NS)
    n[:]=sorted(list(n),key=lambda e:(e.get('localSheetId',''),e.get('name',''),e.text or ''))
  assert ET.canonicalize(ET.tostring(actual,encoding='unicode'))==ET.canonicalize(ET.tostring(expected,encoding='unicode')),name
html=(P/'Mehr-1405-Report.fa.html').read_text(encoding='utf-8')
assert '130,229,879,213' in html and '2,320,109,295' in html
assert '<html lang="fa" dir="rtl">' in html
print('Saved workbook verified: 6 sheets, 199 unique documents, all four staff, rial totals, formulas/caches, missing inputs, RTL and print definitions. HTML totals agree.')
