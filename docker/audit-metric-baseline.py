"""Local baseline audit: one consistent, read-only database transaction."""
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

import frappe
from test_support import init_site

init_site()
try:
    # Frappe's rollback() immediately begins another transaction; end that
    # transaction directly before setting the next transaction read-only.
    frappe.db.sql("ROLLBACK")
    frappe.db.sql("SET TRANSACTION READ ONLY")
    frappe.db.sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")

    def rows(table, fields="*", where=""):
        return frappe.db.sql(f"SELECT {fields} FROM `tab{table}` {where}", as_dict=True)

    from saeenaria_portal.metrics import metric_period_bounds

    actions = rows("Portal Action")
    metrics = {r.name: r for r in rows("Portal Metric")}
    values = rows("Portal Metric Value")
    reviews = rows("Portal Activity Review")
    indexed = defaultdict(list)
    review_index = {r.source_key: r for r in reviews}
    for value in values:
        indexed[(value.metric, str(value.period_start), str(value.period_end), int(value.is_demo or 0))].append(value)
    grouped = defaultdict(list)
    details = []
    for action in actions:
        if not action.metric:
            continue
        metric = metrics.get(action.metric)
        detail = dict(action=action.name, title=action.title, status=action.status,
                      is_demo=int(action.is_demo or 0), metric=action.metric,
                      metric_title=metric.title if metric else None,
                      metric_actual=action.metric_actual, due_date=action.due_date,
                      completed_at=action.completed_at, modified=action.modified)
        review = review_index.get("Portal Action:" + action.name)
        detail["review_status"] = review.status if review else None
        if not metric or not action.due_date:
            detail["finding"] = "invalid_metric_or_due_date"
        else:
            start, end = metric_period_bounds(metric.frequency or "Monthly", action.due_date)
            key = (metric.name, str(start), str(end), int(action.is_demo or 0))
            detail.update(period_start=start, period_end=end,
                          saved_period_differs=(str(action.metric_period_start) != str(start) or str(action.metric_period_end) != str(end)))
            matched = indexed.get(key, [])
            detail["values"] = [dict(name=v.name, actual=v.actual, data_status=v.data_status,
                source=v.source, review_status=(review_index["Portal Metric Value:"+v.name].status
                if "Portal Metric Value:"+v.name in review_index else None)) for v in matched]
            if action.status != "Completed":
                detail["finding"] = "not_completed"
            elif not matched:
                detail["finding"] = "missing_value"
            elif len(matched) > 1:
                detail["finding"] = "duplicate_values"
            elif matched[0].source != "فعالیت مستقیم: " + action.name:
                detail["finding"] = "different_source"
            elif matched[0].data_status != "Valid" or matched[0].actual != action.metric_actual:
                detail["finding"] = "value_mismatch"
            else:
                detail["finding"] = "matched"
            if action.status == "Completed":
                grouped[key].append(action.name)
        details.append(detail)
    counts = {}
    for table in ("Portal Domain", "Portal Assignment", "Portal Action", "Portal Metric", "Portal Metric Value",
                  "Portal Report", "Portal Decision", "Portal Template", "Portal Record", "Portal Holiday",
                  "Portal Activity Review", "Portal Staff Request", "Portal Review Delegation", "Portal Incoming Order"):
        counts[table] = rows(table, "COUNT(*) AS n")[0].n
    customizations = {}
    for table in ("Custom Field", "Property Setter", "Client Script", "Server Script", "Workflow", "Assignment Rule", "Notification", "Data Import", "Report"):
        customizations[table] = rows(table, "COUNT(*) AS n")[0].n
    app_roles = rows("Has Role", "role, COUNT(*) AS users", "WHERE parenttype='User' GROUP BY role ORDER BY role")
    permissions = rows("DocPerm", "parent, role, permlevel, `read`, `write`, `create`, `delete`, `export`, `import`", "WHERE parent LIKE 'Portal %' ORDER BY parent, role, permlevel")
    result = dict(captured_at=datetime.now(timezone.utc).isoformat(), site=frappe.local.site,
                  frappe_version=frappe.__version__, transaction="READ ONLY / CONSISTENT SNAPSHOT",
                  counts=counts, action_statuses=dict(Counter(a.status for a in actions)),
                  real_demo_actions=dict(Counter("demo" if a.is_demo else "real" for a in actions)),
                  review_statuses=dict(Counter(r.status for r in reviews)),
                  linked_findings=dict(Counter(d["finding"] for d in details)), linked_actions=details,
                  multiple_completed_actions_same_period=[dict(key=key, actions=names) for key,names in grouped.items() if len(names)>1],
                  customizations=customizations, role_counts=app_roles, portal_permissions=permissions,
                  users=rows("User", "enabled, user_type, COUNT(*) AS n", "WHERE name NOT IN ('Guest','Administrator') GROUP BY enabled,user_type"),
                  templates=rows("Portal Template", "enabled, COUNT(*) AS n", "GROUP BY enabled"))
    result["completed_actions"] = [dict(name=a.name, title=a.title, metric=a.metric,
        metric_actual=a.metric_actual, metric_period_start=a.metric_period_start,
        metric_period_end=a.metric_period_end, due_date=a.due_date, completed_at=a.completed_at,
        review_status=(review_index["Portal Action:"+a.name].status if "Portal Action:"+a.name in review_index else None))
        for a in actions if a.status == "Completed"]
    result["linked_templates"] = rows("Portal Template", "name, title, metric, enabled", "WHERE COALESCE(metric,'')<>''")
    result["direct_source_values"] = [dict(name=v.name, metric=v.metric, source=v.source,
        period_start=v.period_start, period_end=v.period_end, is_demo=v.is_demo)
        for v in values if (v.source or '').startswith('فعالیت مستقیم:')]
    result["value_statuses"] = dict(Counter(v.data_status for v in values))
    result["custom_portal_permissions"] = rows("Custom DocPerm", "parent, role, permlevel, `read`, `write`, `create`, `delete`", "WHERE parent LIKE 'Portal %'")
    result["custom_fields"] = rows("Custom Field", "dt, fieldname, fieldtype")
    result["property_setters"] = rows("Property Setter", "doc_type, field_name, property, value")
    result["notifications"] = rows("Notification", "name, enabled, document_type, event")
    result["reports"] = rows("Report", "name, ref_doctype, report_type, disabled")
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
finally:
    frappe.db.rollback()
    frappe.destroy()
