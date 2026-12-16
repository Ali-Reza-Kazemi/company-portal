import {chromium} from 'playwright';
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
const page=await browser.newPage({viewport:{width:1600,height:1100},deviceScaleFactor:1});
await page.goto(new URL('Mehr-1405-Report.fa.html',import.meta.url).href);
await page.screenshot({path:new URL('report-preview.png',import.meta.url).pathname.replace(/^\/([A-Z]:)/i,'$1')});
console.log('Report title:',await page.title());
console.log('Tables:',await page.locator('table').count());
await browser.close();
