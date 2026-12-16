import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const root=new URL('../../',import.meta.url),base='http://127.0.0.1:8085',prefix='/api/method/saeenaria_portal.sales_reports.commission_service.';
const env=Object.fromEntries((await fs.readFile(new URL('.env',root),'utf8')).split(/\r?\n/).filter(l=>l.includes('=')&&!l.trim().startsWith('#')).map(l=>{const i=l.indexOf('=');return[l.slice(0,i).trim(),l.slice(i+1).trim().replace(/^["']|["']$/g,'')];}));
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
try{
 const guest=await browser.newContext();
 for(const path of ['/portal-sales/commissions','/portal-sales/kpi-proposal']){const r=await guest.request.get(base+path,{maxRedirects:0});assert.equal(r.status(),301);assert.match(r.headers().location,/login/);}
 const denial=await guest.request.get(base+prefix+'report?month=1405-07');assert.equal(denial.status(),403);await guest.close();
 const context=await browser.newContext({viewport:{width:1600,height:1100}});
 const login=await context.request.post(base+'/api/method/login',{form:{usr:'Administrator',pwd:env.ADMIN_PASSWORD}});assert.equal(login.status(),200,'Existing local sign-in failed');
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/portal-sales/commissions');await page.locator('#summary table').first().waitFor();

 const raw=await context.request.get(base+prefix+'report?month=1405-07'),report=(await raw.json()).message;
 assert.match(await page.locator('#source-meta').innerText(),/۱۴۰۵/);
 assert.equal(await page.locator('#people [name=target]').count(),0);
 assert.equal(await page.locator('#people [name=new_sales_override]').count(),0);
 const automatic=report.view.documents.find(d=>d.payment_origin==='source'&&d.eligible);
 await page.locator('#document-status').selectOption('automatic');
 await page.locator(`#documents [data-document="${automatic.key}"]`).click();
 assert.equal(await page.locator('.payment-line').count(),0);
 assert.ok(await page.locator('.payment-source').count());
 assert.equal(await page.locator('#add-payment').isVisible(),false);
 await page.locator('#close-dialog').click();
 const item=report.view.unresolved_queue.find(q=>{const d=report.view.documents.find(d=>d.key===q.key);return d.payments===null&&d.payment_reconciliation?.remaining>1;});
 await page.locator(`#unresolved [data-document="${item.key}"]`).click();
 const row=page.locator('.payment-line').first();assert.equal(await row.locator('[data-field=date]').getAttribute('type'),'text');
 await row.locator('[data-field=date]').fill('۱۴۰۵/۰۷/۰۱');await row.locator('[data-field=kind]').selectOption('cash');await row.locator('[data-field=confirmed]').check();
 await page.locator('[name=payments_known]').check();await page.locator('#document-form [name=note]').fill('Intercepted date conversion test');
 let payload;await page.route('**/api/method/saeenaria_portal.sales_reports.commission_service.save',async route=>{payload=JSON.parse(route.request().postDataJSON().payload);await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({message:{revision:1}})});});
 await page.locator('#document-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#document-dialog').open);
 assert.equal(payload.payments.at(-1).date,'2026-09-23');assert.ok(payload.payments.every(p=>Object.keys(p).sort().join(',')==='amount,confirmed,date,kind'));
 await page.screenshot({path:new URL('calculator-updated.png',import.meta.url).pathname.replace(/^\/([A-Z]:)/i,'$1')});
 await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false);
 assert.deepEqual(errors,[]);console.log('Shamsi dates and input roundtrip, read-only computed data, missing-only payment forms and mobile layout passed; no inputs persisted.');
 await context.request.post(base+'/api/method/logout');await context.close();
}finally{await browser.close();}
