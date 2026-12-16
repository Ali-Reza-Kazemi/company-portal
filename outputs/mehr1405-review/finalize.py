import pathlib,os,runpy,sys,zipfile,xml.etree.ElementTree as ET
P=pathlib.Path(__file__).parent
if '--patch-builder' in sys.argv:
 f=P/'build.mjs';s=f.read_text(encoding='utf-8');s=s.replace('`=IFERROR(I${r}/H${r},"قابل محاسبه نیست")`','`=IFERROR(I${r}/H${r},"n.a.")`')
 s=s.replace('`=SUM(\'محاسبات\'!E8:E11)/SUM(\'محاسبات\'!D8:D11)`','`=IFERROR(SUM(\'محاسبات\'!E8:E11)/SUM(\'محاسبات\'!D8:D11),"n.a.")`')
 # Source narrative is long enough to need its own width in the KPI detail table.
 s=s.replace("kpi.getRange('I1:I80').format.columnWidth=64;","kpi.getRange('I1:I80').format.columnWidth=64;")
 f.write_text(s,encoding='utf-8');sys.exit(0)
tools=pathlib.Path('C:/Users/alireza.ARIA/.codex/plugins/cache/openai-primary-runtime/spreadsheets/26.1201.11735/skills/spreadsheets/container_tools')
file=P/'Mehr-1405-Commission-KPI.xlsx'
os.fchmod=lambda fd,mode:None
sys.argv=['set_default_font.py',str(file),'--middle','--print-output','خلاصه','--print-input','محاسبات','--print-input','ریز اسناد','--print-input','جزئیات KPI','--print-input','جدول پله‌ها','--print-support','مغایرت‌ها']
# The bundled formatter needs an fchmod compatibility no-op on Windows.
runpy.run_path(str(tools/'set_default_font.py'),run_name='formatter_module')['set_default_font'](str(file),'Helvetica Neue',True,(),(),(),(),(),outputs=['خلاصه'],inputs=['محاسبات','ریز اسناد','جزئیات KPI','جدول پله‌ها'],supports=['مغایرت‌ها'])
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
with zipfile.ZipFile(file) as z:
 parts={i.filename:z.read(i.filename) for i in z.infolist()};infos=z.infolist()
 # Fix only viewing direction. Preserve the artifact-tool authored cells and caches.
 for name in parts:
  if name.startswith('xl/worksheets/sheet') and name.endswith('.xml'):
   root=ET.fromstring(parts[name]);view=root.find('s:sheetViews/s:sheetView',NS)
   if view is not None:view.set('rightToLeft','1')
   parts[name]=ET.tostring(root,encoding='utf-8',xml_declaration=True)
temp=file.with_suffix('.tmp.xlsx')
with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
 for info in infos:z.writestr(info,parts[info.filename])
temp.replace(file)
print('Defaults and right-to-left view applied.')
# Diagnose print role layout semantically.
with zipfile.ZipFile(file) as z:
 fun=runpy.run_path(str(tools/'print_layout.py'))['print_parts']
 changes=fun(z,outputs=['خلاصه'],inputs=['محاسبات','ریز اسناد','جزئیات KPI','جدول پله‌ها'],supports=['مغایرت‌ها'])
 if 'xl/workbook.xml' in changes:
  print('Print name actual',ET.fromstring(z.read('xl/workbook.xml')).find('s:definedNames',NS) is not None)
  before=ET.fromstring(z.read('xl/workbook.xml')).find('s:definedNames',NS)
  after=ET.fromstring(changes['xl/workbook.xml']).find('s:definedNames',NS)
  print('Actual print definitions',[(e.attrib,e.text) for e in before])
  print('Expected print definitions',[(e.attrib,e.text) for e in after])
