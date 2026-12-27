"""Readiness lifecycle and destructive cleanup tests, domain-scoped and rolled back."""

from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.utils import add_days, today
from saeenaria_portal import api, metrics, readiness_cleanup, reviews
from saeenaria_portal.review_policy import request_review
from saeenaria_portal.testing import portal_fixtures
from test_support import init_site

init_site()
audit = None


def denied(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except (frappe.PermissionError, frappe.ValidationError):
        frappe.clear_last_message()
        return
    raise AssertionError("Expected rejection: " + fn.__name__)


try:
    with portal_fixtures() as f:

        def action(**extra):
            frappe.set_user("Administrator")
            return frappe.get_doc(
                dict(
                    doctype="Portal Action",
                    title="Readiness test",
                    domain=f.domains[0],
                    responsible=f.employee,
                    due_date=today(),
                    is_demo=1,
                    **extra,
                )
            ).insert()

        plain = action()
        mandatory = action(require_manager_review=1)
        manager_task = action(status="In Progress", progress=5)
        manager_task.responsible = f.manager
        manager_task.save()
        frappe.set_user(f.manager)
        assert api.dashboard(is_demo=1)["mine"] is True
        assert all(row.responsible == f.manager for row in api.dashboard(is_demo=1)["actions"])
        assert plain.name in [row.name for row in api.dashboard(is_demo=1, mine=0)["actions"]]
        frappe.set_user(f.employee)
        api.update_progress(
            plain.name,
            "In Progress",
            10,
            result="real progress",
            expected_modified=str(plain.modified),
        )
        assert not frappe.db.exists("Portal Activity Review", {"source_name": plain.name})
        api.update_progress(
            mandatory.name, "In Progress", 10, expected_modified=str(mandatory.modified)
        )
        mandatory.reload()
        mandatory.require_manager_review = 0
        denied(mandatory.save)
        mandatory.reload()
        review = frappe.get_doc("Portal Activity Review", {"source_name": mandatory.name})
        denied(reviews.decide, review.name, "Approved", "self", str(review.modified))
        plain.reload()
        request_review("Portal Action", plain.name, str(plain.modified))
        assert frappe.db.exists(
            "Portal Activity Review", {"source_name": plain.name, "status": "Pending"}
        )
        frappe.set_user(f.other)
        denied(request_review, "Portal Action", mandatory.name, str(mandatory.modified))
        frappe.set_user("Administrator")
        old = action()
        frappe.db.set_value("Portal Action", old.name, "due_date", add_days(today(), -5))
        protected = action(obstacle="human obstruction")
        frappe.db.set_value("Portal Action", protected.name, "due_date", add_days(today(), -5))
        commented = action()
        frappe.db.set_value("Portal Action", commented.name, "due_date", add_days(today(), -5))
        commented.add_comment("Comment", "keep this human comment")
        record = frappe.get_doc(
            dict(
                doctype="Portal Record",
                domain=f.domains[0],
                title="Automatic past alarm",
                responsible=f.employee,
                record_type="Supply Request",
                record_date=add_days(today(), -4),
                external_id="inventory-auto-alarm:" + f.token,
                channel="inventory-monitoring",
                is_demo=0,
            )
        ).insert()
        assert not frappe.db.exists("Portal Activity Review", {"source_name": record.name})
        metric = frappe.get_doc(
            dict(
                doctype="Portal Metric",
                domain=f.domains[0],
                title="Personal KPI",
                definition="Test",
                unit="count",
                direction="Higher",
                frequency="Monthly",
            )
        ).insert()

        def value(person, start, end, actual, source="manual"):
            return frappe.get_doc(
                dict(
                    doctype="Portal Metric Value",
                    domain=f.domains[0],
                    metric=metric.name,
                    responsible=person,
                    period_start=start,
                    period_end=end,
                    data_status="Valid",
                    actual=actual,
                    is_demo=1,
                    source=source,
                )
            ).insert()

        value(f.employee, "2020-01-01", "2020-01-31", 10)
        value(f.other, "2020-02-01", "2020-02-29", 900)
        current = value(f.employee, "2020-03-01", "2020-03-31", 15)
        result = metrics.overview(is_demo=1, responsible=f.employee)
        row = next(row for row in result if row["name"] == current.name)
        assert row["change"] == 5, "Previous value must belong to the same person"
        assert all(row["responsible"] == f.employee for row in result)
        auto_metric = value(f.employee, "2020-04-01", "2020-04-30", 1, "پایش خودکار موجودی / test")
        # Only real automatic outputs are eligible; demo data remain available.
        frappe.db.set_value(
            "Portal Metric Value",
            auto_metric.name,
            {"is_demo": 0, "source_updated_at": "2020-05-01"},
        )
        frappe.local.inventory_capture_internal = True
        snapshot = frappe.get_doc(
            dict(
                doctype="Portal Inventory Snapshot",
                domain=f.domains[0],
                responsible=f.employee,
                title="Past computed output",
                kind="Cash",
                period_start="2020-01-01",
                period_end="2020-01-01",
                captured_at="2020-01-01",
                policy="test",
                valuation_basis="test",
                snapshot_hash=f.token,
                revision=1,
                payload="{}",
            )
        ).insert(ignore_permissions=True)
        frappe.local.inventory_capture_internal = False
        preview = readiness_cleanup.plan(domains=[f.domains[0]])
        names = {row["name"] for row in preview["delete"]}
        assert {old.name, record.name, auto_metric.name, snapshot.name} <= names
        assert (
            not {plain.name, mandatory.name, protected.name, commented.name, current.name} & names
        )
        frappe.db.set_single_value("Portal Work Settings", "pause_automatic_work", 1)
        from saeenaria_portal.schedule import generate

        assert generate()["paused"]
        from saeenaria_portal.purchase_reports import workflow

        with patch.object(
            workflow, "build_payload", side_effect=AssertionError("Generated while paused")
        ):
            assert workflow.capture_all()["paused"]
        denied(
            readiness_cleanup.apply, "wrong", domains=[f.domains[0]], audit_path=f.token + ".json"
        )
        preview = readiness_cleanup.plan(domains=[f.domains[0]])
        result = readiness_cleanup.apply(
            preview["digest"], domains=[f.domains[0]], audit_path=f.token + ".json"
        )
        audit = Path(result["audit"])
        assert not frappe.db.exists("Portal Action", old.name)
        assert not frappe.db.exists(
            "Deleted Document", {"deleted_doctype": "Portal Action", "deleted_name": old.name}
        )
        assert not frappe.db.exists("Portal Record", record.name)
        assert not frappe.db.exists("Portal Inventory Snapshot", snapshot.name)
        assert frappe.db.exists("Portal Action", protected.name)
        review.reload()
        mandatory.reload()
        assert (
            review.status == "Not Required"
            and not review.reviewed_by
            and mandatory.status == "In Progress"
        )
        assert not frappe.db.exists(
            "Portal Activity Review",
            {"domain": f.domains[0], "status": ["in", ["Pending", "Returned"]]},
        )
        assert readiness_cleanup.plan(domains=[f.domains[0]])["delete"] == []
        settings = frappe.get_single("Portal Work Settings")
        settings.pause_automatic_work = 0
        settings.save()
        settings.reload()
        assert str(settings.work_start_date) == today()
        assert generate(start="2020-01-01", end="2020-01-02")["created"] == 0

        print(
            "PASS personal default; optional/required/requested review; no self approval; pause; same-person KPI comparison; stale cleanup rejection; actual scoped deletion; activity protection; waiver and idempotency"
        )
finally:
    frappe.db.rollback()
    if audit and audit.exists():
        audit.unlink()
    frappe.destroy()
