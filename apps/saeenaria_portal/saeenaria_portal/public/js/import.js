(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const endpoint = '/api/method/saeenaria_portal.imports.';
  let schemas = [], content = '', ready = false, busy = false, maxBytes = 1000000;
  const fa = value => String(value).replace(/\d/g, digit => '۰۱۲۳۴۵۶۷۸۹'[digit]);
  const schema = () => schemas.find(item => item.doctype === el('type').value);
  function feedback(message, kind = 'error') {
    el('result').hidden = false;
    el('result').dataset.state = kind;
    el('result').textContent = message;
    el('result-details').replaceChildren();
  }
  function controls() {
    for (const id of ['type', 'file', 'preview']) el(id).disabled = busy;
    el('confirm').disabled = busy || !ready;
  }
  function reset() {
    ready = false; content = ''; controls();
    el('result').hidden = true; el('result-details').replaceChildren();
  }
  function table(parent, headers, rows) {
    const table = document.createElement('table');
    table.className = headers[0] === 'سطر فایل' ? 'csv-errors' : 'csv-preview';
    const head = table.createTHead().insertRow();
    headers.forEach(label => { const cell = document.createElement('th'); cell.textContent = label; head.append(cell); });
    const body = table.createTBody();
    rows.forEach(values => { const row = body.insertRow(); values.forEach(value => { row.insertCell().textContent = value ?? ''; }); });
    const wrap = document.createElement('div'); wrap.className = 'csv-table-wrap'; wrap.append(table); parent.append(wrap);
  }
  function selected() {
    reset();
    const item = schema();
    if (!item) return;
    el('type-note').textContent = item.note;
    for (const [id, kind] of [['template-link', 'template'], ['guide-link', 'guide']]) {
      el(id).href = endpoint + 'download_import_help?' + new URLSearchParams({doctype: item.doctype, kind});
    }
    el('field-guide').replaceChildren();
    item.fields.forEach(field => {
      const row = document.createElement('tr');
      const options = (field.options || []).map(option => option.value + ' = ' + option.label).join('؛ ');
      [field.name, field.label, field.required ? 'الزامی' : 'اختیاری / طبق قواعد ثبت', [field.note, options, field.default !== null && field.default !== undefined && field.default !== '' ? 'پیش‌فرض: ' + field.default : ''].filter(Boolean).join(' — ')].forEach(text => {
        const cell = document.createElement('td'); cell.textContent = text; row.append(cell);
      });
      el('field-guide').append(row);
    });
  }
  function serverMessage(payload) {
    try {
      const messages = JSON.parse(payload._server_messages || '[]');
      const last = messages[messages.length - 1];
      const text = new DOMParser().parseFromString(JSON.parse(last).message, 'text/html').body.textContent;
      if (/[\u0600-\u06ff]/.test(text) && !/Traceback|INSERT INTO|pymysql|MySQLdb/.test(text)) return text.slice(0, 500);
    } catch (_) { /* Use the readable fallback below. */ }
    return 'بررسی فایل انجام نشد؛ دسترسی، نام ستون‌ها و قالب فایل را بررسی کنید.';
  }
  async function run(confirm) {
    if (busy || (confirm && !ready)) return;
    if (!confirm && !el('file').files.length) { feedback('ابتدا فایل CSV را انتخاب کنید.'); return; }
    busy = true; ready = false; controls();
    feedback(confirm ? 'در حال ثبت فایل…' : 'در حال بررسی سطرهای فایل…', 'pending');
    try {
      if (!confirm) {
        if (el('file').files[0].size > maxBytes) throw new Error('حداکثر حجم فایل یک مگابایت است.');
        content = await el('file').files[0].text();
      }
      const response = await fetch(endpoint + 'import_csv', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content}, body: JSON.stringify({doctype: el('type').value, content, confirm: confirm ? 1 : 0})});
      const payload = await response.json();
      if (!response.ok || !payload.message) { feedback(serverMessage(payload)); return; }
      const result = payload.message;
      if (!result.valid) {
        feedback(fa(result.errors.length) + ' خطا پیدا شد؛ هیچ سطری ثبت نشد. فایل را اصلاح و دوباره بررسی کنید.');
        table(el('result-details'), ['سطر فایل', 'علت خطا'], result.errors.map(error => [fa(error.row), error.message || 'مقدار ستون‌ها را با راهنمای فایل تطبیق دهید.']));
      } else if (confirm) {
        feedback(fa(result.created) + ' سطر با موفقیت ثبت شد.', 'success');
      } else {
        ready = true;
        feedback(fa(result.rows) + ' سطر معتبر است. هنوز اطلاعاتی ثبت نشده؛ برای ثبت، دکمه تأیید را بزنید. نمایش حداکثر ۱۰ سطر نخست:', 'success');
        const rows = result.preview || [];
        const keys = Object.keys(rows[0] || {});
        const fields = schema().fields;
        table(el('result-details'), keys.map(key => fields.find(field => field.name === key)?.label || key), rows.map(row => keys.map(key => {
          const field = fields.find(item => item.name === key);
          return field?.options?.find(option => option.value === row[key])?.label || row[key];
        })));
      }
    } catch (error) {
      feedback(error.message === 'حداکثر حجم فایل یک مگابایت است.' ? error.message : confirm ? 'پاسخ ثبت دریافت نشد؛ پیش از تلاش دوباره، سوابق را بررسی کنید.' : 'نتیجه بررسی دریافت نشد؛ اتصال را بررسی و دوباره تلاش کنید.');
    } finally { busy = false; controls(); }
  }
  el('type').addEventListener('change', selected);
  el('file').addEventListener('change', reset);
  el('preview').addEventListener('click', () => run(false));
  el('confirm').addEventListener('click', () => run(true));
  el('preview').disabled = true;
  fetch(endpoint + 'import_catalog').then(response => { if (!response.ok) throw new Error(); return response.json(); }).then(payload => {
    schemas = payload.message.schemas; maxBytes = payload.message.max_bytes;
    el('type').replaceChildren();
    schemas.forEach(item => { const option = document.createElement('option'); option.value = item.doctype; option.textContent = item.label; el('type').append(option); });
    selected();
  }).catch(() => { feedback('قالب و راهنما دریافت نشد؛ صفحه را دوباره بارگذاری کنید.'); el('preview').disabled = true; });
})();
