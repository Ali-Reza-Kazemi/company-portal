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
 const q=report.view.unresolved_queue.find(q=>{const d=report.view.documents.find(d=>d.key===q.key);return d.payments===null&&d.channel&&d.history&&d.payment_reconciliation?.remaining>1;});
 await page.locator(`#unresolved [data-document="${q.key}"]`).click();
 assert.equal(await page.locator('[name=payments_known]').isVisible(),false);
 await page.locator('#document-form [name=note]').fill('Intercepted save-flow test');
 await page.locator('#document-form button[type=submit]').click();assert.match(await page.locator('#document-error').innerText(),/روش دریافت/);
 const row=page.locator('.payment-line').first();await row.locator('[data-field=kind]').selectOption('cash');await row.locator('[data-field=date]').fill('۱۴۰۵/۰۷/۰۱');await row.locator('[data-field=confirmed]').check();
 let saved=false;
 await page.route('**/api/method/saeenaria_portal.sales_reports.commission_service.save',async route=>{const p=JSON.parse(route.request().postDataJSON().payload);assert.ok(p.payments?.length);saved=true;report.view.unresolved_queue=report.view.unresolved_queue.filter(x=>x.key!==q.key);await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({message:{revision:2}})});});
 await page.route('**/api/method/saeenaria_portal.sales_reports.commission_service.report?*',async route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({message:report})}));
 await page.locator('#document-form button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#document-error').textContent.includes('اکنون سند بعدی'));
 assert.ok(saved);assert.equal(await page.locator(`#unresolved [data-document="${q.key}"]`).count(),0);assert.notEqual(await page.locator('#document-title').innerText(),`سند ${q.number} (${q.key})`);assert.deepEqual(errors,[]);
 console.log('Missing fields blocked; payment rows saved without extra completeness checkbox; resolved row removed and next document opened. Network writes intercepted, no live data changed.');
 await context.close();
}finally{await browser.close();}
