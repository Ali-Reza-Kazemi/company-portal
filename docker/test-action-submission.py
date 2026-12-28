"""Idempotent portal creation against installed Frappe; fixtures roll back."""

from unittest.mock import patch

import frappe
from frappe.utils import today
from saeenaria_portal import api
from saeenaria_portal.testing import portal_fixtures
from test_support import init_site

init_site()


def denied(fn, error=frappe.ValidationError):
    try:
        fn()
    except error:
        frappe.clear_last_message()
        return
    raise AssertionError("Expected rejection")


try:
    with portal_fixtures() as f:
        frappe.set_user(f.employee)
        key = "submit_" + f.token + "_one"
        data = dict(
            title="Submission test",
            domain=f.domains[0],
            responsible=f.employee,
            due_date=today(),
            is_demo=1,
            request_key=key,
        )
        denied(lambda: api.save_action({**data, "title": "   "}))
        assert not frappe.db.exists("Portal Action", {"domain": f.domains[0]})
        first = api.save_action(data)
        assert api.save_action(data) == first
        assert frappe.db.count("Portal Action", {"domain": f.domains[0]}) == 1
        denied(lambda: api.save_action({**data, "title": "Changed after uncertain response"}))
        assert frappe.db.count("Portal Action", {"domain": f.domains[0]}) == 1
        # Force the pre-insert lookup to miss an existing key. The real unique
        # index must reject the insert and the race recovery must find the row.
        original_get = frappe.db.get_value
        missed = [False]

        def miss_once(doctype, filters=None, *args, **kwargs):
            if (
                doctype == "Portal Action"
                and isinstance(filters, dict)
                and "submission_key" in filters
                and not missed[0]
            ):
                missed[0] = True
                return None
            return original_get(doctype, filters, *args, **kwargs)

        with patch.object(frappe.db, "get_value", side_effect=miss_once):
            assert api.save_action(data) == first
        assert missed[0] and frappe.db.count("Portal Action", {"domain": f.domains[0]}) == 1
        second = api.save_action({**data, "request_key": "submit_" + f.token + "_two"})
        assert second != first
        saved = frappe.get_doc("Portal Action", first)
        api.update_progress(
            first,
            "In Progress",
            20,
            result="Keep later edits",
            expected_modified=str(saved.modified),
        )
        assert api.save_action(data) == first
        assert frappe.db.get_value("Portal Action", first, "progress") == 20
        saved.reload()
        saved.submission_key = "forbidden_change"
        denied(saved.save, frappe.PermissionError)
        denied(lambda: api.save_action({**data, "request_key": "bad"}))
        frappe.set_user(f.manager)
        third = api.save_action(data)
        assert third not in (first, second), "Keys must be scoped to the signed-in user"
        frappe.set_user(f.hr)
        denied(lambda: api.save_action(data), frappe.PermissionError)
        frappe.set_user(f.employee)
        legacy = api.save_action({k: v for k, v in data.items() if k != "request_key"})
        assert legacy not in (first, second, third)
        print(
            "PASS blank title saves zero; correction saves once; retries reuse id; changed payload rejected; database unique race recovered; explicit new work allowed; later edits preserved; key immutable and user-scoped; legacy clients compatible"
        )
finally:
    frappe.db.rollback()
    frappe.destroy()
