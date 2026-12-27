/* Flat navigation: ordinary links, native keyboard behavior, server-authorized extras. */
(()=>{
 'use strict';
 const header=document.querySelector('body > header'),main=document.querySelector('body > main');
 if(!header||!main)return;
 document.body.classList.add('portal-ui');
 main.id=main.id||'portal-main';
 const skip=document.createElement('a');skip.href='#'+main.id;skip.className='ui-skip';skip.textContent='رفتن به محتوای اصلی';
 main.tabIndex=-1;document.body.prepend(skip);
 const nav=document.createElement('nav');nav.className='ui-navigation';nav.setAttribute('aria-label','بخش‌های اصلی پورتال');
 const links=new Map();
 function add(url,label){
  if(links.has(url))return;
  const link=document.createElement('a');link.href=url;link.textContent=label;
  if(location.pathname.replace(/\/$/,'')===url)link.setAttribute('aria-current','page');
  nav.append(link);links.set(url,link);
 }
 add('/portal','کارها و عملکرد');add('/portal-staff','مرخصی و مأموریت');add('/portal-reviews','بررسی و تأیید');
 // Capture links already rendered for this user's permissions before hiding duplicate navigation.
 for(const link of header.querySelectorAll('a[href]')){
  const url=link.getAttribute('href');
  if(['/portal-sales','/portal-purchase','/portal-inventory','/portal-products','/portal-admin'].includes(url))add(url,link.textContent.trim());
 }
 add('/portal-training','آموزش');add('/portal-account','حساب من');
 header.append(nav);
 const context=document.createElement('div');context.className='ui-page-context';
 const brand=document.createElement('span');brand.textContent='صائین آریا';
 const separator=document.createElement('span');separator.textContent='/';separator.setAttribute('aria-hidden','true');
 const title=document.createElement('span');title.textContent=document.querySelector('h1')?.textContent||document.title;
 context.append(brand,separator,title);main.prepend(context);
 fetch('/api/method/saeenaria_portal.api.environment_navigation')
  .then(response=>response.ok?response.json():Promise.reject())
  .then(payload=>{
   for(const link of payload.message?.links||[]){
    if(['/portal-sales','/portal-purchase','/portal-inventory','/portal-products','/portal-admin'].includes(link.url))add(link.url,link.label);
    if(link.kind==='records'){
     add(link.url,'تنظیمات و فرم‌ها');
    }
    if(link.kind==='build')add(link.url,link.label);
   }
   const order=['/portal','/portal-staff','/portal-reviews','/portal-sales','/portal-purchase','/portal-inventory','/portal-products','/portal-admin','/desk/saeenaria-portal/portal-domain','/desk/build','/portal-training','/portal-account'];
   for(const url of order)if(links.has(url))nav.append(links.get(url));
  })
  .catch(()=>{});
 for(const region of main.querySelectorAll('.scroll,.table-wrap,.purchase-scroll')){
  region.tabIndex=0;region.setAttribute('role','region');region.setAttribute('aria-label','جدول؛ برای مشاهده ستون‌های بیشتر پیمایش کنید');
 }
})();

/* Add a private attachment to the Portal Action before saving progress. */
(function(){
 const form=document.getElementById('progress-form'),dialog=document.getElementById('progress-dialog');
 if(!form||!dialog)return;
 const resultField=document.getElementById('update-result');
 const fileLabel=document.createElement('label');fileLabel.textContent='پیوست فایل (اختیاری)';fileLabel.htmlFor='progress-attachment';
 const fileInput=document.createElement('input');fileInput.id='progress-attachment';fileInput.type='file';fileInput.accept='*/*';fileInput.multiple=true;fileInput.style.width='100%';
 const fileHelp=document.createElement('small');fileHelp.className='muted';fileHelp.textContent='فایل به همین کار پیوست می‌شود؛ حداکثر حجم مجاز سامانه اعمال خواهد شد.';
 resultField?.after(fileLabel,fileInput,fileHelp);
 const existing=document.createElement('div');fileHelp.after(existing);
 let selectedAction=null,uploading=false;
 function showFiles(){existing.replaceChildren();for(const file of selectedAction?.attachments||[]){const row=document.createElement('p'),link=document.createElement('a');link.textContent=file.file_name;link.href=file.file_url;link.target='_blank';link.rel='noopener';row.append(link);if(file.can_delete){const remove=document.createElement('button');remove.type='button';remove.textContent='حذف / جایگزینی';remove.onclick=async()=>{remove.disabled=true;try{const response=await fetch('/api/method/saeenaria_portal.attachments.remove',{method:'POST',headers:{'Content-Type':'application/json','X-Frappe-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},body:JSON.stringify({name:file.name})});const payload=await response.json();if(!response.ok||payload.exc)throw Error('حذف فایل مجاز نیست یا انجام نشد.');selectedAction.attachments=selectedAction.attachments.filter(f=>f.name!==file.name);showFiles();}catch(e){document.getElementById('progress-feedback').textContent=e.message;remove.disabled=false;}};row.append(remove);}existing.append(row);}}
 const uploaded=new Set();fileInput.addEventListener('change',()=>uploaded.clear());
 const originalOpen=window.openProgress;
 if(typeof originalOpen==='function'){
  window.openProgress=function(action){selectedAction=action;fileInput.value='';uploaded.clear();showFiles();fileInput.disabled=!action.can_attach;fileHelp.textContent=action.can_attach?'چند فایل را همزمان انتخاب کنید. برای جایگزینی، فایل قبلی را حذف و فایل تازه را انتخاب کنید.':'پیوست‌های تأییدشده فقط قابل مشاهده‌اند؛ برای اصلاح، ابتدا مدیر باید کار را برگرداند.';return originalOpen.apply(this,arguments);};
 }
 async function upload(){
  if(!selectedAction)return;
  const files=[...fileInput.files];
  if(files.some(file=>file.size>50*1024*1024))throw Error('حجم هر فایل باید حداکثر ۵۰ مگابایت باشد.');
  for(const file of files){
  if(uploaded.has(file))continue;
  const data=new FormData();data.append('file',file,file.name);data.append('action',selectedAction.name);
  const token=document.querySelector('meta[name=csrf-token]')?.content||'';
  const response=await fetch('/api/method/saeenaria_portal.attachments.upload',{method:'POST',headers:{'X-Frappe-CSRF-Token':token},body:data});
  const payload=await response.json().catch(()=>({}));
  if(!response.ok||payload.exc)throw Error('آپلود فایل انجام نشد؛ نوع یا حجم فایل را بررسی کنید.');
  uploaded.add(file);const saved=payload.message;selectedAction.attachments=selectedAction.attachments||[];selectedAction.attachments.push({name:saved.name,file_name:saved.file_name,file_url:'/api/method/saeenaria_portal.attachments.download?name='+saved.name,can_delete:true});showFiles();
  }
  fileInput.value='';
 }
 form.addEventListener('submit',async event=>{
  if(uploading){event.preventDefault();event.stopImmediatePropagation();return;}
  if(!fileInput.files?.length)return;
  event.preventDefault();event.stopImmediatePropagation();uploading=true;
  const button=document.getElementById('save-progress'),feedback=document.getElementById('progress-feedback');
  if(button)button.disabled=true;fileInput.disabled=true;document.getElementById('cancel-progress').disabled=true;
  try{
   feedback.textContent='در حال آپلود فایل…';await upload();
   feedback.textContent='فایل پیوست شد؛ در حال ذخیره پیشرفت…';
   await form.onsubmit.call(form,event);
  }catch(error){feedback.textContent=error.message;}
  finally{uploading=false;fileInput.disabled=false;document.getElementById('cancel-progress').disabled=false;if(button)button.disabled=false;}
 },true);
 dialog.addEventListener('close',()=>{fileInput.value='';selectedAction=null;});
})();

/* Task inbox attention layer: keeps manager's open work visible without changing task data. */
(function(){
 const card=document.getElementById('tasks-card');
 if(!card)return;
 const key='saeenaria-task-inbox:'+location.pathname;
 let newNames=new Set();
 let known;
 try{known=new Set(JSON.parse(localStorage.getItem(key)||'[]'));}catch(_){known=new Set();}
 const heading=card.querySelector('h2');
 const alert=document.createElement('div');alert.className='task-alert';alert.hidden=true;alert.setAttribute('role','status');
 const message=document.createElement('strong');const actions=document.createElement('span');const enable=document.createElement('button');enable.type='button';enable.textContent='فعال‌سازی اعلان مرورگر';
 enable.onclick=async()=>{if('Notification' in window){try{await Notification.requestPermission();message.textContent='اعلان مرورگر فعال شد.';}catch(_){message.textContent='اعلان داخلی پورتال فعال است.';}}};
 alert.append(message,actions,enable);heading?.after(alert);
 function show(text,overdue=false){message.textContent=text;actions.textContent='';alert.classList.toggle('overdue',overdue);alert.hidden=false;}
 function applyRows(items){
  const rows=[...card.querySelectorAll('#rows tr')];
  const byTitle=new Map(items.map(item=>[item.title,item]));
  for(const row of rows){
   const title=row.cells[0]?.textContent?.replace(/^جدید/,'').trim()||'';
   const item=byTitle.get(title)||items.find(x=>title.startsWith(x.title));
   if(!item)continue;
   row.classList.toggle('task-row-new',newNames.has(item.name));
   row.classList.toggle('task-row-overdue',item.timing_status==='Overdue');
   row.classList.toggle('task-row-today',item.timing_status==='Due Today');
   row.dataset.timingStatus=item.timing_status||'';
  }
  const tbody=card.querySelector('#rows');
  if(!tbody)return;
  [...tbody.querySelectorAll('tr')].sort((a,b)=>{
   const rank=x=>x.dataset.timingStatus==='Overdue'?0:x.dataset.timingStatus==='Due Today'?1:2;
   return rank(a)-rank(b);
  }).forEach(row=>tbody.append(row));
 }
 async function poll(){
  try{
   const scope=document.getElementById('filter-scope')?.value||'';
   const domain=document.getElementById('filter-domain')?.value||'';
   const demo=document.getElementById('filter-demo')?.value||'0';
   const response=await fetch('/api/method/saeenaria_portal.api.dashboard?'+new URLSearchParams({domain,is_demo:demo,mine:scope,responsible:document.getElementById('filter-responsible')?.value||'',start:'',end:''}));
   const payload=await response.json();if(!response.ok||payload.exc)return;
   const items=payload.message?.actions||[];const names=new Set(items.map(item=>item.name));
   if(known.size){newNames=new Set(items.filter(item=>!known.has(item.name)).map(item=>item.name));}
   if(newNames.size){show('کار جدید به کارتابل اضافه شد: '+newNames.size+' مورد');if('Notification' in window&&Notification.permission==='granted')new Notification('کار جدید در پورتال',{body:newNames.size+' کار جدید برای بررسی ثبت شده است.'});}
   known=names;localStorage.setItem(key,JSON.stringify([...known]));
   const overdue=items.filter(item=>item.timing_status==='Overdue').length;
   if(!newNames.size&&overdue)show('توجه: '+overdue+' کار عقب‌افتاده در کارتابل دارید.',true);
   applyRows(items);
  }catch(_){/* the normal dashboard load remains the source of truth */}
 }
 poll();setInterval(poll,60000);
})();
