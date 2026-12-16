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

 for(const key of ['Sale:56233','Sale:56313']){assert.ok(!report.view.unresolved_queue.some(q=>q.key===key));const d=report.view.documents.find(d=>d.key===key);assert.equal(d.total_amount,0);assert.equal(d.payment_result.not_applicable,true);}
 for(const key of ['Sale:56193','Sale:56329']){
  assert.ok(report.view.unresolved_queue.some(q=>q.key===key));
  await page.locator(`#unresolved [data-document="${key}"]`).click();
  assert.equal(await page.locator('.payment-line').count(),1);assert.equal(await page.locator('.payment-source').count(),0);
  const row=page.locator('.payment-line').first();assert.equal(await row.locator('[data-field=kind]').inputValue(),'check');assert.equal(await row.locator('[data-field=confirmed]').isChecked(),false);
  assert.equal(await page.locator('#document-form button[type=submit]').isVisible(),true);assert.match(await page.locator('#document-guide').innerText(),/اصلاح مستند/);
  await page.locator('#close-dialog').click();
 }
 assert.deepEqual(errors,[]);console.log('Zero-receivable invoices 13602/13606 no longer request payment; source cheques in 13555/13614 are editable with explicit fresh confirmation. No records modified.');
 await context.close();
}finally{await browser.close();}
