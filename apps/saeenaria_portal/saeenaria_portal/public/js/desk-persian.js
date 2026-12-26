(()=>{
 // Native Select labels use translations/fa.csv; keep other legacy translations for now.
 const labels={"Portal Calendar Sync":"وضعیت دریافت تقویم","name":"شناسه","Saeenaria Portal":"پورتال صائین آریا","Portal Action":"اقدامات کاری","Portal Assignment":"عضویت و نقش واحد","Portal Decision":"تصمیم‌های مدیریت","Portal Domain":"واحدها و حوزه‌ها","Portal Holiday":"تعطیلات کاری","Portal Metric":"شناسنامه شاخص‌ها","Portal Metric Value":"مقادیر شاخص‌ها","Portal Policy":"قواعد پورتال","Portal Record":"ورودی‌های عملیاتی","Portal Report":"گزارش‌های حوزه","Portal Template":"برنامه‌های تکرارشونده","Sidebar Menu":"منوی کناری","No Target":"هدف تعیین نشده","Closed":"بسته‌شده"};
 function translate(){
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
  while(n=walker.nextNode()){if(n.parentElement?.closest('script,style,input,textarea,[contenteditable="true"],.ql-editor,.code-editor'))continue;const t=n.nodeValue.trim();if(labels[t])n.nodeValue=n.nodeValue.replace(t,labels[t]);}
  for(const e of document.querySelectorAll('[title],[aria-label]'))for(const attr of ['title','aria-label']){const text=e.getAttribute(attr);if(labels[text])e.setAttribute(attr,labels[text]);}
  if(labels[document.title])document.title=labels[document.title];
 }
 if(window.frappe){frappe._messages=frappe._messages||{};Object.assign(frappe._messages,labels);}
 let pending=false;const schedule=()=>{if(pending)return;pending=true;requestAnimationFrame(()=>{pending=false;translate();});};
 translate();new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true,characterData:true});
})();
