"""Read-only translations regression and fingerprints for local browser testing."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
import frappe
from test_support import init_site

init_site()
try:
    frappe.db.sql('ROLLBACK')
    frappe.db.sql('SET TRANSACTION READ ONLY')
    frappe.db.sql('START TRANSACTION WITH CONSISTENT SNAPSHOT')
    app = Path('/workspace/apps/saeenaria_portal/saeenaria_portal')
    root = Path('/home/frappe/workspace/portal-bench/apps/frappe/frappe')
    tables = [r[0] for r in frappe.db.sql("SELECT name FROM tabDocType WHERE name LIKE 'Portal %' AND issingle=0 ORDER BY name")]
    fingerprints = {}
    for table in (tables + ['DocPerm', 'Custom DocPerm', 'Has Role', 'User Permission', 'DocShare'] if '--snapshot' in sys.argv else []):
        rows = frappe.db.sql(f'SELECT * FROM `tab{table}` ORDER BY name', as_dict=True)
        fingerprints[table] = dict(count=len(rows), sha256=hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest())
    users = frappe.db.sql('SELECT name,enabled,user_type,language FROM tabUser ORDER BY name', as_dict=True)
    fingerprints['user_settings'] = hashlib.sha256(json.dumps(users, sort_keys=True).encode()).hexdigest()
    if '--snapshot' in sys.argv:
        print(json.dumps(fingerprints, sort_keys=True))
    else:
        from frappe.translate import get_translations_from_apps, get_translations_from_csv
        source = (app/'public/js/desk-persian.js').read_text()
        labels = json.loads(re.search(r'const labels=(\{.*?\});', source).group(1))
        selected = set()
        for doctype, fieldnames in [('Portal Action', ['status','priority']), ('Portal Metric Value',['data_status']), ('Portal Record',['record_type']), ('Portal Decision',['status'])]:
            for name in fieldnames:
                selected.update(frappe.get_meta(doctype).get_field(name).options.splitlines())
        assert len(selected) == 31
        assert not selected.intersection(labels)
        assert len(labels) == 17
        assert {'Closed', 'No Target', 'name', 'Portal Metric', 'Sidebar Menu'} <= set(labels)
        csv = get_translations_from_csv('fa','saeenaria_portal')
        payload = dict(source=source, translation_js=(root/'public/js/frappe/translate.js').read_text(),
                       parser=(root/'public/js/frappe/form/controls/select.js').read_text().split('function parse_option',1)[1],
                       formatter=re.search(r'Select: (function \(value, df\) \{.*?\n\t\})', (root/'public/js/frappe/form/formatters.js').read_text(), re.S).group(1),
                       selected=sorted(selected), csv=csv,
                       languages={lang:get_translations_from_apps(lang) for lang in ('fa','en')})
        script = """
        let input='';process.stdin.on('data',x=>input+=x);process.stdin.on('end',()=>{
          const p=JSON.parse(input),vm=require('vm');let count=0;
          for(const [lang,messages] of Object.entries(p.languages)){
            const body={};const ctx={frappe:{_messages:{...messages}},window:{},document:{body,createTreeWalker:()=>({nextNode:()=>null}),querySelectorAll:()=>[],title:''},NodeFilter:{SHOW_TEXT:4},MutationObserver:class{observe(){}},is_null:v=>v==null};
            vm.createContext(ctx);vm.runInContext(p.translation_js,ctx);ctx.__=ctx.frappe._;
            vm.runInContext('function parse_option'+p.parser,ctx);vm.runInContext(p.source,ctx);
            ctx.frappe.form={formatters:{Data:value=>value}};vm.runInContext('frappe.form.formatters.Select='+p.formatter,ctx);
            for(const key of p.selected){const result=ctx.parse_option(key,'Portal Record');const expected=lang==='fa'?p.csv[key]:key;
              if(result.value!==key||result.label!==expected)throw Error(lang+': '+key+' -> '+result.label);count++;
              if(ctx.frappe.form.formatters.Select(key,{})!==expected)throw Error('List formatter: '+lang+': '+key);count++;
            }
          }
          console.log(JSON.stringify({passed:count,languages:['fa','en'],rawValuesUnchanged:true,legacyScriptIncluded:true}));
        });
        """
        result = subprocess.run(['node','-e',script],input=json.dumps(payload),text=True,capture_output=True,check=True)
        print(result.stdout.strip())
finally:
    frappe.db.rollback()
    frappe.destroy()
