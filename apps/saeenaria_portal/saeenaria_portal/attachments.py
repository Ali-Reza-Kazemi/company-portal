"""Private action evidence, scoped to the action and its review lifecycle."""

import frappe

from saeenaria_portal.permissions import admin, domains, managed_domains, roles


class ActionEvidenceMixin:
    def on_trash(self):
        # File.on_trash removes the blob before doc_event hooks run.
        guard(self)
        return super().on_trash()


def action_for_file(file):
    if file.attached_to_doctype == "Portal Action" and file.attached_to_name:
        return frappe.get_doc("Portal Action", file.attached_to_name)


def check_read(action):
    user = frappe.session.user
    allowed = user != "Guest" and (
        user in (action.responsible, action.owner)
        or admin(user)
        or "Company Director" in roles(user)
        or action.domain in managed_domains(user)
        or bool(set(domains(action.responsible)) & set(managed_domains(user)))
        or frappe.db.exists(
            "File",
            {
                "attached_to_doctype": "Portal Action",
                "attached_to_name": action.name,
                "owner": user,
            },
        )
    )
    if not allowed:
        from saeenaria_portal.reviews import can_view

        review = frappe.db.get_value(
            "Portal Activity Review",
            {"source_type": "Portal Action", "source_name": action.name},
            "name",
        )
        allowed = bool(review and can_view(frappe.get_doc("Portal Activity Review", review), user))
    if not allowed:
        frappe.throw("اجازه مشاهده پیوست این کار را ندارید", frappe.PermissionError)


def editable(action, owner=None, lock=False):
    user = frappe.session.user
    reviewed = False
    review = frappe.db.get_value(
        "Portal Activity Review",
        {"source_type": "Portal Action", "source_name": action.name},
        ["name", "status"],
        as_dict=True,
        for_update=lock,
    )
    if review:
        reviewed = review.status not in ("Pending", "Returned", "Not Required")
    return bool(
        user != "Guest"
        and (admin(user) or user == action.responsible)
        and (not owner or owner == user or admin(user))
        and not reviewed
    )


def guard(doc, method=None):
    action = action_for_file(doc)
    before = doc.get_doc_before_save()
    if before and (before.attached_to_doctype, before.attached_to_name) != (
        doc.attached_to_doctype,
        doc.attached_to_name,
    ):
        if action_for_file(before) or action:
            frappe.throw(
                "برای تعویض پیوست، فایل قبلی را حذف و فایل تازه را بارگذاری کنید",
                frappe.PermissionError,
            )
    if not action:
        return
    if not editable(action, None if doc.is_new() else doc.owner, lock=True):
        frappe.throw(
            "تغییر پیوست فقط برای مسئول کار و پیش از بررسی نهایی مجاز است", frappe.PermissionError
        )
    if not doc.is_private:
        frappe.throw("پیوست کار باید خصوصی باشد")


def action_files(action):
    try:
        check_read(action)
    except frappe.PermissionError:
        frappe.clear_last_message()
        return []
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "Portal Action",
            "attached_to_name": action.name,
            "is_folder": 0,
        },
        fields=["name", "file_name", "owner"],
        order_by="creation asc",
    )
    for file in files:
        file.file_url = "/api/method/saeenaria_portal.attachments.download?name=" + file.name
        file.can_delete = editable(action, file.owner)
    return files


@frappe.whitelist()
def download(name):
    file = frappe.get_doc("File", name)
    action = action_for_file(file)
    if not action:
        frappe.throw("پیوست کار یافت نشد", frappe.PermissionError)
    check_read(action)
    frappe.local.response.filename = file.file_name
    frappe.local.response.filecontent = file.get_content()
    frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
def remove(name):
    file = frappe.get_doc("File", name)
    if not action_for_file(file):
        frappe.throw("پیوست کار یافت نشد", frappe.PermissionError)
    guard(file)
    file.delete(ignore_permissions=True)
    return True


@frappe.whitelist(methods=["POST"])
def upload(action):
    doc = frappe.get_doc("Portal Action", action)
    if not editable(doc, lock=True):
        frappe.throw("اجازه تغییر پیوست این کار را ندارید", frappe.PermissionError)
    incoming = frappe.request.files.get("file")
    if not incoming or not incoming.filename:
        frappe.throw("فایلی انتخاب نشده است")
    content = incoming.stream.read(50 * 1024 * 1024 + 1)
    if len(content) > 50 * 1024 * 1024:
        frappe.throw("حجم هر فایل باید حداکثر ۵۰ مگابایت باشد")
    file = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": incoming.filename,
            "content": content,
            "is_private": 1,
            "attached_to_doctype": "Portal Action",
            "attached_to_name": doc.name,
        }
    ).insert(ignore_permissions=True)
    return {"name": file.name, "file_name": file.file_name}
