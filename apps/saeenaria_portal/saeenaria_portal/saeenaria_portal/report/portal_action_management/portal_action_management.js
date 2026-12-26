frappe.query_reports["Portal Action Management"] = {
    filters: [
        {fieldname: "domain", label: "حوزه", fieldtype: "Link", options: "Portal Domain"},
        {fieldname: "responsible", label: "مسئول", fieldtype: "Link", options: "User"},
        {fieldname: "from_date", label: "از موعد", fieldtype: "Date"},
        {fieldname: "to_date", label: "تا موعد", fieldtype: "Date"},
        {fieldname: "is_demo", label: "داده آزمایشی", fieldtype: "Check", default: 0}
    ]
};
