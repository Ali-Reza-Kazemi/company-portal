/* Exercise the actual portal controller, not a copy of its logic. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync('apps/saeenaria_portal/saeenaria_portal/public/js/action-entry.js','utf8');
const storage=new Map();
function mount(api,load=async()=>{}){
 const ids=['new-action','action-feedback','action-inputs','title','description','responsible','require-review','responsible-all','domain','priority','start','due','status','progress','obstacle','result','demo'];
 const fields=Object.fromEntries(ids.map(id=>[id,{value:'',checked:false,disabled:false,dataset:{},focus(){}}]));
 fields.responsible.value='employee';fields.responsible.selectedOptions=[{textContent:'Employee'}];fields.domain.value='test';fields.priority.value='Normal';fields.due.value='2027-01-01';fields.status.value='Open';fields.progress.value='0';fields.demo.value='1';
 const button={disabled:false,textContent:''};
 const form={dataset:{user:'employee'},valid:true,reportValidity(){return this.valid;},querySelector(){return button;}};
 const context={document:{getElementById:id=>id==='action'?form:fields[id]},crypto:webcrypto,Uint8Array,sessionStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},PortalCalendar:{toISO:value=>value},api,load};
 vm.runInNewContext(source,context);
 return {fields,form,button,submit:()=>form.onsubmit({preventDefault(){}})};
}
(async()=>{
 let calls=[];let release;
 const gate=new Promise(resolve=>{release=resolve;});
 let app=mount(async(method,args)=>{calls.push(args.data);await gate;return 'ACT-TEST-1';});
 app.form.valid=false;await app.submit();assert.equal(calls.length,0);
 app.form.valid=true;app.fields.title.value='   ';await app.submit();assert.equal(calls.length,0);
 app.fields.title.value='Corrected title';
 const saving=app.submit();await app.submit();assert.equal(calls.length,1);
 // The request receipt cannot depend on controls that change while it saves.
 app.fields.responsible.selectedOptions=[];
 release();await saving;
 assert.equal(app.fields['action-feedback'].dataset.state,'success');
 assert.equal(app.fields.title.value,'Corrected title');
 assert.equal(app.button.disabled,true);assert.equal(app.fields['action-inputs'].disabled,true);
 await app.submit();assert.equal(calls.length,1);
 app=mount(async()=>{throw Error('Must not create after reload');});
 await app.submit();assert.equal(app.button.disabled,true);
 app.fields['new-action'].onclick();assert.equal(app.button.disabled,false);
 let attempts=0;let keys=[];
 app=mount(async(method,args)=>{keys.push(args.data.request_key);if(!attempts++)throw Error('Lost response');return 'ACT-TEST-2';},async()=>{throw Error('Refresh failed');});
 app.fields.title.value='Second intentional task';
 await app.submit();assert.equal(app.button.disabled,false);
 await app.submit();assert.equal(keys[0],keys[1]);assert.notEqual(keys[0],calls[0].request_key);
 assert.equal(app.button.disabled,true);assert.equal(app.fields['action-feedback'].dataset.state,'success');
 assert.match(app.fields['action-feedback'].textContent,/ACT-TEST-2/);
 console.log('PASS invalid title and native validation do not submit; busy and saved requests cannot submit twice; receipt survives refresh failure and reload; only explicit new draft changes the request key');
})().catch(error=>{console.error(error);process.exitCode=1;});
