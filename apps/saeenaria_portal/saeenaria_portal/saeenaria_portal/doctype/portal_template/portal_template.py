import frappe
from frappe.model.document import Document
from saeenaria_portal.permissions import can_assign, can_domain

class PortalTemplate(Document):
    def validate(self):
        words=(self.description or "").split()
        self.description_preview=(" ".join(words[:12])+("…" if len(words)>12 else ""))[:140]
        self.responsible_name=frappe.db.get_value("User",self.responsible,"full_name") if self.responsible else ""
        if self.frequency == "Weekly" and self.weekday not in range(7):
            frappe.throw("روز هفته معتبر را انتخاب کنید")
        if self.metric:
            metric = frappe.db.get_value("Portal Metric", self.metric, ["domain", "frequency"], as_dict=True)
            if not metric:
                frappe.throw("شاخص انتخاب‌شده یافت نشد")
            if metric.domain != self.domain:
                frappe.throw("حوزه قالب و شاخص مستقیم باید یکسان باشد")
            if metric.frequency and self.frequency != metric.frequency:
                frappe.throw("تناوب قالب باید با تناوب شاخص مستقیم یکسان باشد")

        if self.responsible:
            if not frappe.db.get_value("User", self.responsible, "enabled"):
                frappe.throw("مسئول باید کاربر فعال باشد")
            if self.responsible != frappe.session.user and not can_assign(frappe.session.user,self.domain):
                frappe.throw("واگذاری به دیگران فقط برای مدیر واحد مجاز است",frappe.PermissionError)
            if not can_domain(self.responsible,self.domain,write=True):
                if not self.allow_external_responsible or not can_assign(frappe.session.user,self.domain):
                    frappe.throw("مسئول را از حوزه انتخاب‌شده انتخاب کنید یا نمایش همه کاربران را فعال کنید")
                if frappe.db.get_value("User",self.responsible,"user_type") != "System User":
                    frappe.throw("مسئول باید حساب فعال سامانه داشته باشد")
