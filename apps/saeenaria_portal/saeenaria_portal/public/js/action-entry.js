/* A saved entry stays saved; only an explicit new draft starts a new request. */
(()=>{
 'use strict';
 const form=document.getElementById('action');
 if(!form)return;
 const field=id=>document.getElementById(id);
 const button=form.querySelector('button[type=submit]');
 const fresh=field('new-action'),feedback=field('action-feedback'),inputs=field('action-inputs');
 const storageKey='saeenaria-action-draft:'+form.dataset.user;
 const newKey=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
 let draft,busy=false;
 try{draft=JSON.parse(sessionStorage.getItem(storageKey)||'null');}catch{}
 if(!draft||!/^([a-f0-9]{32})$/.test(draft.key||''))draft={key:newKey(),name:null};
 const remember=()=>{try{sessionStorage.setItem(storageKey,JSON.stringify(draft));}catch{}};
 const savedMessage=()=>{feedback.dataset.state='success';feedback.textContent='✓ کار با شناسه «'+draft.name+'» ثبت شده است. برای ثبت کار دیگری، «ثبت کار جدید» را بزنید.';button.disabled=true;inputs.disabled=true;button.textContent='ثبت شده';};
 remember();
 if(draft.name)savedMessage();
 fresh.onclick=()=>{
  if(busy)return;
  draft={key:newKey(),name:null};remember();
  for(const id of ['title','description','obstacle','result'])field(id).value='';
  field('status').value='Open';field('progress').value='0';
  field('require-review').checked=false;
  feedback.textContent='';feedback.dataset.state='';
  inputs.disabled=false;button.disabled=false;button.textContent='ثبت اقدام';field('title').focus();
 };
 form.onsubmit=async event=>{
  event.preventDefault();
  if(busy||draft.name)return;
  if(!form.reportValidity())return;
  const title=field('title').value.trim();
  if(!title){feedback.dataset.state='error';feedback.textContent='لطفاً عنوان کار را وارد کنید.';field('title').focus();return;}
  busy=true;button.disabled=true;fresh.disabled=true;inputs.disabled=true;button.textContent='در حال ثبت…';
  feedback.dataset.state='pending';feedback.textContent='در حال ثبت اقدام؛ لطفاً صبر کنید…';
  try{
   if(field('responsible').disabled||!field('responsible').value)throw Error('لطفاً مسئول را از فهرست کاربران حوزه انتخاب کنید.');
   const recipient=field('responsible').selectedOptions[0]?.textContent||'مسئول انتخاب‌شده';
   const data={request_key:draft.key,require_manager_review:field('require-review').checked?1:0,allow_external_responsible:field('responsible-all').checked?1:0,title,description:field('description').value,domain:field('domain').value,responsible:field('responsible').value,priority:field('priority').value,start_date:PortalCalendar.toISO(field('start').value)||null,due_date:PortalCalendar.toISO(field('due').value),status:field('status').value,progress:Number(field('progress').value),obstacle:field('obstacle').value,result:field('result').value,is_demo:Number(field('demo').value)};
   if(data.start_date&&data.due_date<data.start_date)throw Error('موعد نباید پیش از تاریخ شروع باشد.');
   const name=await api('save_action',{data},true);
   if(typeof name!=='string'||!name)throw Error('پاسخ ثبت دریافت نشد؛ با همین فرم دوباره تلاش کنید.');
   draft.name=name;remember();savedMessage();
   feedback.textContent='✓ اقدام «'+title+'» با شناسه «'+name+'» برای «'+recipient+'» ثبت شد. برای کار بعدی، «ثبت کار جدید» را بزنید.';
   try{await load();}catch{feedback.textContent+=' فهرست به‌روز نشد؛ کار ثبت شده است و می‌توانید فهرست را تازه کنید.';}
  }catch(error){feedback.dataset.state='error';feedback.textContent='ثبت اقدام انجام نشد: '+error.message;}
  finally{busy=false;fresh.disabled=false;inputs.disabled=Boolean(draft.name);button.disabled=Boolean(draft.name);button.textContent=draft.name?'ثبت شده':'ثبت اقدام';}
 };
})();
