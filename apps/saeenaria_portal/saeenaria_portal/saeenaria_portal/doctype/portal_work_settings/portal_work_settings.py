from frappe.model.document import Document
from frappe.utils import cint, today


class PortalWorkSettings(Document):
    def validate(self):
        previous = self.get_doc_before_save()
        if previous and cint(previous.pause_automatic_work) and not cint(self.pause_automatic_work):
            self.work_start_date = today()
