"""Document-level repair signals shared by sales and inventory reports."""

# Sepidar party verified against official invoice 13534 (InvoiceId 56126).
REPAIR_TECHNICIANS = {
    '8573': 'وحید واشقانی فراهانی',
    '4762': 'مهدی ملکی',
    '4398': 'حسین طاهری',
}


def technician_repair_reason(row):
    identities = str(row.get('CommissionBrokerPartyIds') or '').split(',')
    names = [REPAIR_TECHNICIANS[i.strip()] for i in identities if i.strip() in REPAIR_TECHNICIANS]
    return 'نام تعمیرکار در درصد سهم: ' + '، '.join(dict.fromkeys(names)) if names else None


def annotate_share_warnings(invoices, sellers, suggestions=None):
    """Surface differences for human review; never infer repair from a name mismatch."""
    from saeenaria_portal.sales_reports.matching import customer_name

    def normalized(name):
        return sorted(customer_name(name).replace('\u200c', ' ').split())

    for invoice in invoices:
        proposal = (invoice.get('repair_sales_proposal') or {}) if invoice.get('is_repair') else (suggestions or {}).get(invoice['key'], {})
        seller = invoice.get('repair_sales_seller') if invoice.get('is_repair') else invoice.get('seller')
        seller = seller or proposal.get('seller') or invoice.get('quotation_creator_seller')
        name = sellers.get(seller) or invoice.get('sepidar_salesperson_name') or ''
        shares = invoice.get('commission_share_names') or []
        different = [share for share in shares if normalized(share) != normalized(name)] if name else []
        invoice['share_salesperson_name'] = name
        invoice['share_review_warning'] = (
            'نام درصد سهم با کارشناس فروش متفاوت است؛ احتمال تعمیرکار یا غلط املایی: ' + '، '.join(different)
            if different else 'کارشناس فروش مشخص نیست؛ نام‌های درصد سهم را بررسی کنید: ' + '، '.join(shares)
            if shares and not name else ''
        )
