from pathlib import Path
import shutil

app = Path('apps/saeenaria_portal/saeenaria_portal')
source = Path('outputs/mehr1405-review/Mehr-1405-Report.fa.html').read_text(encoding='utf-8')
source = source.replace('<style>', '''<link rel="stylesheet" href="/assets/saeenaria_portal/css/typography.css">
<link rel="stylesheet" href="/assets/saeenaria_portal/css/branding.css?v=5">
<link rel="stylesheet" href="/assets/saeenaria_portal/css/portal-ui.css?v=4">
<style>''', 1)
source = source.replace('font-family:Tahoma,Arial,sans-serif;', 'font-family:var(--portal-font-family, Tahoma),Arial,sans-serif;', 1)
source = source.replace('p,li{font-size:14px}', 'p,li{font-size:16px}')
source = source.replace('font-size:12px;font-variant', 'font-size:14px;font-variant')
source = source.replace('</style><main>', '''.report-nav{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:20px;padding:14px;background:#edf3f6}.report-actions{display:flex;gap:16px;flex-wrap:wrap}.report-nav a{font-size:16px}.archive-note{border-right:4px solid #9a6c15;padding:12px;background:#fff5da}@media print{.report-nav{display:none}}
</style><main>
<header><nav class="report-nav" aria-label="مسیر گزارش"><div class="report-actions"><a href="/portal-sales">گزارش ماهانه فروش</a><a href="/api/method/saeenaria_portal.www.portal_sales_mehr_1405.download_workbook">دریافت اکسل گزارش</a></div>{% include "saeenaria_portal/templates/includes/account_header.html" %}</nav></header>
<p class="archive-note">نسخه ثابت برای بررسی مالی، بر مبنای استخراج ۱۴۰۵/۰۹/۱۱. این صفحه با دریافت مجدد گزارش فروش به‌روزرسانی نمی‌شود. ارقام مشروط و موارد تعیین‌نشده همچنان نیازمند تأیید مالی هستند.</p>''',1)
source = source.replace('در مسیر اصلی هیچ دریافت مجدد پورتال، ذخیره تنظیمات، ایجاد snapshot جدید، تغییر دیتابیس، ثبت مالی یا ویرایش فایل پیوست انجام نشده است. فقط فایل‌های تحلیلی خروجی در پوشه کاری ساخته شدند.', 'در مرحله استخراج و محاسبه، هیچ دریافت مجدد پورتال، ذخیره تنظیمات، ایجاد snapshot جدید، تغییر دیتابیس، ثبت مالی یا ویرایش فایل پیوست انجام نشد. این نسخه اکنون برای مشاهده در زیرمجموعه بخش فروش بایگانی شده است؛ انتشار صفحه، داده‌های مبنای محاسبه یا وضعیت تسویه را تغییر نمی‌دهد.')
(app/'www/portal-sales-mehr-1405.html').write_text(source,encoding='utf-8')
archive = app/'sales_reports/archives'
archive.mkdir(exist_ok=True)
shutil.copyfile('outputs/mehr1405-review/Mehr-1405-Commission-KPI.xlsx',archive/'mehr-1405-commission-kpi.xlsx')
parent=app/'www/portal-sales.html'
text=parent.read_text(encoding='utf-8')
anchor='<main><section class="purchase-report">'
if '/portal-sales/commission-1405-07' in text:
 print('Protected report page and workbook archive updated; parent link already exists.')
 raise SystemExit(0)
assert text.count(anchor)==1
text=text.replace(anchor, '''<main><section class="purchase-report" aria-labelledby="commission-review-title"><h2 id="commission-review-title">گزارش‌های پورسانت و پاداش</h2><p><a href="/portal-sales/commission-1405-07">محاسبه پورسانت و شبیه‌سازی KPI مهر ۱۴۰۵</a></p><p>نسخه ثابت برای بررسی واحد مالی و مدیرعامل؛ ارقام مشروط و تأییدهای موردنیاز مالی در گزارش مشخص شده‌اند.</p></section><section class="purchase-report">''',1)
parent.write_text(text,encoding='utf-8')
print('Protected report page, parent navigation and workbook archive prepared.')
