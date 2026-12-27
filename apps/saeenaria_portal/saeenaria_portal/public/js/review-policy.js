/* Employee requests are explicit; managerial requirements remain server-authorized. */
for(const doctype of ['Portal Action','Portal Record','Portal Metric Value','Portal Report']){
 frappe.ui.form.on(doctype,{refresh(frm){
  if(frm.is_new()||frm.is_dirty()||(frm.doc.responsible||frm.doc.owner)!==frappe.session.user)return;
  frm.add_custom_button('درخواست بررسی مدیر',()=>frappe.call({method:'saeenaria_portal.review_policy.request_review',args:{source_type:doctype,source_name:frm.doc.name,expected_modified:frm.doc.modified},callback:()=>frm.reload_doc()}));
 }});
}
