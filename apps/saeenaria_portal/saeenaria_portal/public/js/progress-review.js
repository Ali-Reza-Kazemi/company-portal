/* Show the effective review requirement without changing the saved policy. */
window.PortalProgressReview={
 configure(action,input,help){
  const mandatory=Number(action.require_manager_review)===1;
  const requested=Number(action.review_requested)===1;
  input.checked=mandatory||requested;
  input.disabled=mandatory||requested;
  help.textContent=mandatory?'تأیید مدیر در تعریف این کار الزامی شده است؛ ثبت پیشرفت این الزام را حذف نمی‌کند.':requested?'درخواست بررسی قبلاً ثبت شده و محفوظ است.':'با انتخاب این گزینه، فعالیت برای بررسی مدیر ارسال می‌شود.';
 },
 request(input){return input.checked&&!input.disabled?1:0;}
};
