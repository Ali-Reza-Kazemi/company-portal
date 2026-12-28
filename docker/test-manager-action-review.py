"""Manager-owned activities retain review policy and route to other managers."""

import frappe
from frappe.utils import today
from saeenaria_portal import api, reviews
from saeenaria_portal.testing import portal_fixtures
from test_support import init_site

init_site()
try:
    with portal_fixtures() as f:
        frappe.get_doc(
            dict(
                doctype="Portal Assignment",
                user=f.hr,
                domain=f.domains[0],
                enabled=1,
                is_manager=1,
            )
        ).insert()
        frappe.set_user(f.manager)
        name = api.save_action(
            dict(
                title="Manager own mandatory review",
                domain=f.domains[0],
                responsible=f.manager,
                due_date=today(),
                require_manager_review=1,
                is_demo=1,
                request_key="review_manager_" + f.token,
            )
        )
        task = frappe.get_doc("Portal Action", name)
        assert task.require_manager_review == 1 and task.review_requested == 0
        assert not frappe.db.exists("Portal Activity Review", {"source_name": name})
        api.update_progress(
            name, "In Progress", 10, expected_modified=str(task.modified), request_review=0
        )
        task.reload()
        assert task.require_manager_review == 1 and task.review_requested == 0
        api.update_progress(
            name,
            "Completed",
            100,
            result="Completed by manager as employee",
            expected_modified=str(task.modified),
            request_review=0,
        )
        task.reload()
        assert task.require_manager_review == 1 and task.progress == 100
        review = frappe.get_doc("Portal Activity Review", {"source_name": name})
        assert review.status == "Pending"
        for user in (f.hr, f.director, "Administrator", f.manager):
            frappe.set_user(user)
            row = next(r for r in reviews.overview(is_demo=1)["reviews"] if r.name == review.name)
            assert row.can_review
        # Replacing a domain manager changes access to existing pending work.
        hr_assignment = frappe.db.get_value(
            "Portal Assignment", {"user": f.hr, "domain": f.domains[0]}, "name"
        )
        replacement_assignment = frappe.db.get_value(
            "Portal Assignment", {"user": f.employee, "domain": f.domains[0]}, "name"
        )
        frappe.db.set_value("Portal Assignment", hr_assignment, "enabled", 0)
        assert not reviews.can_review(review, f.hr)
        frappe.db.set_value("Portal Assignment", replacement_assignment, "is_manager", 1)
        assert reviews.can_view(review, f.employee) and reviews.can_review(review, f.employee)
        frappe.db.set_value("Portal Assignment", replacement_assignment, "is_manager", 0)
        assert not reviews.can_review(review, f.employee)
        frappe.db.set_value("Portal Assignment", hr_assignment, "enabled", 1)
        frappe.set_user(f.manager)
        reviews.decide(
            review.name, "Approved", "Manager self approval authorized", str(review.modified)
        )
        review.reload()
        assert review.status == "Approved" and review.reviewed_by == f.manager
        frappe.set_user(f.other)
        assert not reviews.can_view(review, f.other)
    print(
        "PASS manager-owned completion keeps requirement; second manager, director, administrator review; manager replacement updates existing queue; manager self approval audited; unrelated user denied"
    )
finally:
    frappe.db.rollback()
    frappe.destroy()
