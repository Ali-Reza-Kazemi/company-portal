"""Portal task regressions with real roles; all fixtures are rolled back."""

import datetime
import io
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.utils import getdate, today
from saeenaria_portal import api
from saeenaria_portal.attachments import action_files, download, editable, remove, upload
from saeenaria_portal.testing import portal_fixtures
from test_support import init_site
from werkzeug.datastructures import FileStorage

init_site()


def denied(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except frappe.PermissionError:
        frappe.clear_last_message()
        return
    raise AssertionError("Expected permission error: " + fn.__name__)


try:
    with portal_fixtures() as f:
        frappe.db.set_single_value("Portal Work Settings", "pause_automatic_work", 0)
        # A manager may select a System User without a portal role.
        user_doc = frappe.get_doc("User", f.other)
        role = frappe.get_doc(
            dict(doctype="Role", role_name="Task Test " + f.token, desk_access=1)
        ).insert()
        user_doc.set("roles", [{"role": role.name}])
        user_doc.save()
        for dt in ("Portal Action", "Portal Domain"):
            frappe.get_doc(
                dict(
                    doctype="Custom DocPerm",
                    parent=dt,
                    role=role.name,
                    read=1,
                    select=1,
                    permlevel=0,
                )
            ).insert(ignore_permissions=True)
            frappe.clear_cache(doctype=dt)
        frappe.clear_cache(user=f.other)
        action = frappe.get_doc(
            dict(
                doctype="Portal Action",
                title="Task regression",
                domain=f.domains[0],
                responsible=f.other,
                allow_external_responsible=1,
                due_date=today(),
                is_demo=1,
            )
        ).insert()
        frappe.set_user(f.other)
        rows = api.dashboard(is_demo=1, mine=1)["actions"]
        row = next(a for a in rows if a.name == action.name)
        assert row.can_update, "Cross-domain assignee cannot update"
        assert not frappe.has_permission("Portal Action", "write", doc=action), (
            "Fixture must have a read-only Desk role"
        )
        api.update_progress(
            name=action.name,
            status="In Progress",
            progress=25,
            result="Prepared",
            request_review=1,
            expected_modified=str(row.modified),
        )
        before_upload = frappe.db.get_value("Portal Action", action.name, "modified")
        files = []
        for filename, content in [
            ("evidence.txt", b"task evidence regression"),
            ("second.txt", b"second task evidence"),
        ]:
            with patch.object(
                frappe.local,
                "request",
                SimpleNamespace(
                    files={"file": FileStorage(stream=io.BytesIO(content), filename=filename)}
                ),
                create=True,
            ):
                saved = upload(action.name)
            files.append(frappe.get_doc("File", saved["name"]))
        file, file2 = files
        assert frappe.db.get_value("Portal Action", action.name, "modified") == before_upload, (
            "Uploading must preserve the optimistic progress token"
        )
        assert len(action_files(action)) == 2
        for user in (f.other, f.manager, "Administrator"):
            frappe.set_user(user)
            download(file.name)
            assert frappe.local.response.filecontent in (
                b"task evidence regression",
                "task evidence regression",
            )
        frappe.set_user(f.hr)
        denied(download, file.name)
        denied(remove, file.name)
        denied(upload, action.name)
        denied(
            api.update_progress,
            name=action.name,
            status="In Progress",
            progress=50,
            expected_modified=str(action.modified),
        )
        frappe.set_user(f.other)
        remove(file2.name)
        assert len(action_files(action)) == 1
        current = frappe.get_doc("Portal Action", action.name)
        api.update_progress(
            name=action.name,
            status="Completed",
            progress=100,
            result="Completed",
            expected_modified=str(current.modified),
        )
        review = frappe.db.get_value(
            "Portal Activity Review",
            dict(source_type="Portal Action", source_name=action.name),
            "name",
        )
        frappe.set_user("Administrator")
        frappe.db.set_value("Portal Activity Review", review, "status", "Approved")
        frappe.set_user(f.other)
        assert not editable(action, file.owner)
        denied(upload, action.name)
        denied(remove, file.name)
        denied(frappe.delete_doc, "File", file.name, ignore_permissions=True)
        download(file.name)
        assert frappe.local.response.filecontent in (
            b"task evidence regression",
            "task evidence regression",
        )
        frappe.set_user("Administrator")
        assert (
            len(
                api.dashboard(domain=f.domains[0], is_demo=1, mine=0, responsible=f.employee)[
                    "actions"
                ]
            )
            == 0
        )
        assert action.name in [
            a.name
            for a in api.dashboard(domain=f.domains[0], is_demo=1, mine=0, responsible=f.other)[
                "actions"
            ]
        ]
        template = frappe.get_doc(
            dict(
                doctype="Portal Template",
                title="Recurring regression",
                domain=f.domains[0],
                responsible=f.employee,
                frequency="Daily",
                enabled=1,
                preparation_days=3,
            )
        ).insert()
        from saeenaria_portal.schedule import generate, next_workday

        day = getdate(today())
        while day.weekday() in (3, 4) or frappe.db.exists(
            "Portal Holiday", dict(date=day, enabled=1)
        ):
            day += datetime.timedelta(days=1)
        generate(day, day)
        generated = frappe.get_doc(
            "Portal Action", {"schedule_key": f"{template.name}:{day.isoformat()}"}
        )
        assert getdate(generated.start_date) == day
        holidays = {
            getdate(d)
            for d in frappe.get_all("Portal Holiday", filters={"enabled": 1}, pluck="date")
        }
        assert getdate(generated.due_date) == next_workday(
            day + datetime.timedelta(days=3), holidays
        )
        name = generated.name
        generate(day, day)
        assert frappe.db.count("Portal Action", {"schedule_key": generated.schedule_key}) == 1
        print(
            "PASS: cross-domain progress, person filter, private evidence download/replace/lock, recurring preparation and idempotency"
        )
finally:
    frappe.db.rollback()
    frappe.destroy()
