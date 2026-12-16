"""Inventory/customer reports calculated from Sepidar facts and portal policy only."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .calculations import (
    convert_mapping,
    day,
    is_service_item,
    key,
    number,
    SEDIMENT_BASELINE_DATE,
    settings_values,
    shift_months,
    text,
)


def months_between(older, newer):
    return (
        None
        if older is None
        else max(0, (newer.year - older.year) * 12 + newer.month - older.month)
    )


def saturday(value):
    return value - timedelta(days=(value.weekday() - 5) % 7)


def sediment_period_end(period):
    until = period.get("until")
    cancelled_from = period.get("cancelled_from")
    return min(until, cancelled_from) if until and cancelled_from and cancelled_from < until else until


def report_sediment_periods(periods):
    return [
        {"from": period["from"].isoformat(),
         "until": sediment_period_end(period).isoformat() if sediment_period_end(period) else None}
        for period in periods
    ]


def weekly_sales(daily_rows, start, end):
    rows = []
    for sale in daily_rows:
        stamp = day(sale["DocumentDate"])
        if start <= stamp <= end:
            gross = sale.get("GrossSalesRial")
            discount = sale.get("DiscountRial")
            rows.append({**sale, "WeekStart": saturday(stamp),
                         "DiscountPercent": number(discount) * 100 / number(gross)
                         if discount is not None and gross is not None and number(gross) else None})
    return rows


def add_sale(row, quantity, value, gross, discount):
    row["NetQty"] += number(quantity)
    if row["NetSalesRial"] is not None:
        row["NetSalesRial"] = None if value is None else row["NetSalesRial"] + number(value)
    for field, amount in (("GrossSalesRial", gross), ("DiscountRial", discount)):
        if row[field] is not None:
            row[field] = None if amount is None else row[field] + number(amount)


def build_reports(mapping_rows, settings_rows, inventory, sales, calculated, today, weeks=12,
                  sediment_award_baseline_items=None, sediment_award_end=None):
    mapping = {key(row["ItemCode"]): row for row in convert_mapping(mapping_rows)}
    excluded_sediment_sales = {
        key(row.get("کد مرجع دستی") or row.get("کد کالا"))
        for row in mapping_rows if row.get("ExcludeSedimentSales")
    }
    manual_sediment = {}
    for source in mapping_rows:
        periods = source.get("ManualSedimentPeriods") or []
        from_date = source.get("ManualSedimentFrom")
        until_date = day(source["ManualSedimentUntil"]) if source.get("ManualSedimentUntil") else None
        if not periods and (from_date or until_date):
            periods = [{"from": from_date or SEDIMENT_BASELINE_DATE.isoformat(), "until": until_date.isoformat() if until_date else None,
                        "reason": source.get("ManualSedimentReason") or "تعیین دستی مدیریت", "mode": "manual" if from_date else "auto",
                        "closed_by_manual": bool(until_date)}]
        if periods:
            code = key(source.get("کد مرجع دستی") or source.get("کد کالا"))
            manual_sediment[code] = [{
                "from": day(p["from"]),
                "until": day(p["until"]) if p.get("until") else None,
                "cancelled_from": day(p["cancelled_from"]) if p.get("cancelled_from") else None,
                "reason": text(p.get("reason")),
                "mode": p.get("mode", "manual"),
                "closed_by_manual": bool(p.get("closed_by_manual")),
                "released": bool(p.get("released")),
            } for p in periods]
    service_codes = {
        key(row.get("ItemCode"))
        for row in [*inventory, *sales]
        if is_service_item(row.get("ItemTitle"))
    }
    service_codes.update(
        code for code, row in mapping.items() if is_service_item(row.get("ItemTitle"))
    )
    by_reference = defaultdict(list)
    for row in sales:
        code = key(row.get("ItemCode"))
        if code in service_codes or code not in mapping or day(row["DocumentDate"]) > today:
            continue
        by_reference[key(mapping[code]["EffectiveReference"])].append(row)
    prices = {}
    for row in inventory:
        if row.get("UnitPrice") is not None and number(row["UnitPrice"]) > 0:
            code = key(row["ItemCode"])
            prices[code] = max(prices.get(code, Decimal(0)), number(row["UnitPrice"]))
    policy = settings_values(settings_rows)
    cutoff = shift_months(today, -int(policy["پنجره تأیید بازگشت فروش"]))
    baseline_cutoff = shift_months(SEDIMENT_BASELINE_DATE, -int(policy["پنجره تأیید بازگشت فروش"]))
    historical_sediment = {
        (str(row.get("StockId")), key(row.get("ItemCode"))): row
        for row in calculated.get("sediment_baseline_orders", [])
        if row.get("StockId") is not None
        and key(row.get("ItemCode")) == key(row.get("EffectiveReference"))
        and number(row.get("ReferenceInventoryQty")) > 0
        and row.get("SedimentReason") != "عادی"
    }
    historical_end_dates = calculated.get("sediment_baseline_end_dates", {})
    sediment = []
    baseline_sales_only = []
    manual_sales_only = []
    for row in calculated["orders"]:
        ref = key(row["ItemCode"])
        override = manual_sediment.get(ref)
        active_period = next((p for p in reversed(override or []) if p["from"] <= today and (sediment_period_end(p) is None or today < sediment_period_end(p))), None)
        manual_active = bool(active_period and active_period.get("mode") != "auto")
        last_period = override[-1] if override else None
        manual_exited = bool(last_period and last_period.get("closed_by_manual") and not last_period.get("released")
                             and last_period.get("until") and today >= last_period["until"]
                             and (not last_period.get("cancelled_from") or today < last_period["cancelled_from"])
                             and not manual_active)
        baseline = historical_sediment.get((str(row.get("StockId")), ref)) if not override else None
        baseline_candidate = baseline is not None
        current_active = number(row["ReferenceInventoryQty"]) > 0 and row["SedimentReason"] != "عادی"
        historical_active = baseline_candidate and current_active
        baseline_key = str(row.get("StockId")) + "|" + ref
        baseline_end = historical_end_dates.get(baseline_key)
        if row.get("StockId") is None or ref != key(row["EffectiveReference"]) or ref in service_codes:
            continue
        if manual_exited or (override and not current_active and not manual_active):
            manual_sales_only.append(dict(
                StockId=row["StockId"], StockTitle=row["StockTitle"], ItemCode=row["ItemCode"],
                ItemTitle=row["ItemTitle"], Category=row["Category"],
                SedimentReason="سوابق بازه‌های رسوب دستی",
                ManualSedimentPeriods=report_sediment_periods(override),
            ))
        if manual_exited:
            continue
        if not manual_active and not current_active and not baseline_candidate:
            continue
        if baseline_candidate and not current_active and not manual_active:
            baseline_sales_only.append(dict(
                StockId=row["StockId"], StockTitle=row["StockTitle"], ItemCode=row["ItemCode"], ItemTitle=row["ItemTitle"],
                Category=row["Category"], SedimentReason=baseline["SedimentReason"] + " (مبنای ۱۴۰۵/۰۵/۱۵)",
                FromHistoricalBaseline=True, HistoricalBaselineThrough=baseline_end,
            ))
            continue
        previous = max(
            (
                sale
                for sale in by_reference[ref]
                if str(sale.get("StockId")) == str(row["StockId"])
                and day(sale["DocumentDate"]) < (active_period["from"] if manual_active else baseline_cutoff if historical_active else cutoff)
                and number(sale["Quantity"]) > 0
            ),
            key=lambda sale: day(sale["DocumentDate"]),
            default=None,
        )
        previous_date = day(previous["DocumentDate"]) if previous else None
        quantity, average = (
            number(row["ReferenceInventoryQty"]),
            number(row["AverageMonthlyNetSales"]),
        )
        excess = max(Decimal(0), quantity - max(Decimal(0), average) * policy["حداکثر پوشش مجاز"])
        price = prices.get(ref)
        sediment.append(
            dict(
                StockId=row["StockId"],
                StockTitle=row["StockTitle"],
                ItemCode=row["ItemCode"],
                ItemTitle=row["ItemTitle"],
                Category=row["Category"],
                CurrentStock=quantity,
                AverageMonthlySales=average,
                CoverageMonths=row["CoverageMonths"],
                MaxAllowedCoverage=policy["حداکثر پوشش مجاز"],
                ActiveMonthsRecent=row["ActiveMonthsRecent"],
                SedimentReason=("رسوب دستی از " + active_period["from"].isoformat() + (" · " + active_period["reason"] if active_period["reason"] else "")) if manual_active else (baseline["SedimentReason"] + " (مبنای ۱۴۰۵/۰۵/۱۵)") if historical_active else row["SedimentReason"],
                ManualSedimentPeriods=report_sediment_periods(override) if override else None,
                FromHistoricalBaseline=historical_active and not manual_active,
                AutoSedimentFrom=override[-1]["until"].isoformat() if manual_exited else SEDIMENT_BASELINE_DATE.isoformat() if not manual_active and not historical_active else None,
                HistoricalBaselineThrough=baseline_end if historical_active else None,
                DormancyMonths=months_between(previous_date, today),
                PreviousSaleJalali=text(previous.get("JalaliDate")) or None if previous else None,
                OfficialUnitPriceRial=price,
                ExcessInventoryQty=excess,
                ExcessInventoryValueRial=excess * price if price is not None else None,
                OrderControl=row["OrderControl"],
            )
        )

    # Target customers use the full net purchase history of a reference across stocks.
    history = {}
    for ref in {key(row["ItemCode"]) for row in sediment}:
        grouped = {}
        for sale in by_reference[ref]:
            customer = sale.get("CustomerId")
            if not customer:
                continue
            group = grouped.setdefault(
                str(customer),
                dict(
                    customer=customer,
                    quantity=Decimal(0),
                    value=Decimal(0),
                    missing_value=False,
                    invoices=set(),
                    last=None,
                    items=set(),
                    name="",
                    expert="",
                    metadata_date=None,
                ),
            )
            quantity = number(sale["Quantity"])
            stamp = day(sale["DocumentDate"])
            group["quantity"] += quantity
            if sale.get("NetPrice") is None:
                group["missing_value"] = True
            else:
                group["value"] += number(sale["NetPrice"])
            if group["metadata_date"] is None or stamp >= group["metadata_date"]:
                group["name"] = " ".join(
                    filter(
                        None, [text(sale.get("CustomerName")), text(sale.get("CustomerLastName"))]
                    )
                )
                group["expert"] = (
                    text(sale.get("CustomerGroupTitle")) or "بدون کارشناس/نیازمند تعیین گروه"
                )
                group["metadata_date"] = stamp
            if sale.get("DocumentType") == "Sale":
                group["invoices"].add(sale["DocumentId"])
            if quantity > 0:
                group["last"] = max(group["last"] or stamp, stamp)
                group["items"].add(text(sale["ItemCode"]) + " - " + text(sale.get("ItemTitle")))
        history[ref] = grouped
    targets = []
    for item in sediment:
        for group in history[key(item["ItemCode"])].values():
            if group["quantity"] <= 0:
                continue
            age = months_between(group["last"], today)
            temperature = (
                "نامشخص"
                if age is None
                else "گرم"
                if age <= 6
                else "قابل‌بازگشت"
                if age <= 18
                else "قدیمی/اتفاقی"
            )
            targets.append(
                dict(
                    StockId=item["StockId"],
                    StockTitle=item["StockTitle"],
                    Category=item["Category"],
                    ReferenceCode=item["ItemCode"],
                    ReferenceTitle=item["ItemTitle"],
                    CurrentStock=item["CurrentStock"],
                    ExcessValueRial=item["ExcessInventoryValueRial"],
                    DormancyMonths=item["DormancyMonths"],
                    SedimentReason=item["SedimentReason"],
                    CustomerId=group["customer"],
                    CustomerName=group["name"],
                    ExpertGroup=group["expert"],
                    CustomerTemperature=temperature,
                    PurchasedItems=" | ".join(sorted(group["items"])),
                    HistoricalNetQty=group["quantity"],
                    HistoricalNetSalesRial=None if group["missing_value"] else group["value"],
                    InvoiceCount=len(group["invoices"]),
                    LastPurchaseDate=group["last"],
                )
            )

    first, end = saturday(today) - timedelta(weeks=weeks), saturday(today)
    daily = {}
    for item in [*sediment, *baseline_sales_only, *manual_sales_only]:
        ref = key(item["ItemCode"])
        for sale in by_reference[ref]:
            stamp = day(sale["DocumentDate"])
            if item.get("ManualSedimentPeriods") and not any(date.fromisoformat(p["from"]) <= stamp and (not p.get("until") or stamp < date.fromisoformat(p["until"])) for p in item["ManualSedimentPeriods"]):
                continue
            if item.get("ManualSedimentFrom") and stamp < date.fromisoformat(item["ManualSedimentFrom"]):
                continue
            if item.get("ManualSedimentUntil") and stamp >= date.fromisoformat(item["ManualSedimentUntil"]):
                continue
            if item.get("AutoSedimentFrom") and stamp < date.fromisoformat(item["AutoSedimentFrom"]):
                continue
            if item.get("FromHistoricalBaseline") and stamp < SEDIMENT_BASELINE_DATE:
                continue
            if item.get("FromHistoricalBaseline") and item.get("HistoricalBaselineThrough") and stamp > day(item["HistoricalBaselineThrough"]):
                continue
            if not item.get("ManualSedimentFrom") and not item.get("FromHistoricalBaseline"):
                automatic_from = date.fromisoformat(item.get("AutoSedimentFrom") or SEDIMENT_BASELINE_DATE.isoformat())
                if stamp < automatic_from:
                    continue
            if str(sale.get("StockId")) != str(item["StockId"]):
                continue
            if ref in excluded_sediment_sales:
                continue
            expert = text(sale.get("CustomerGroupTitle")) or "بدون کارشناس/نیازمند تعیین گروه"
            ident = (
                stamp,
                str(item["StockId"]),
                ref,
                str(sale.get("CustomerId") or 0),
                expert,
                str(sale.get("DocumentType") or ""),
                str(sale.get("DocumentId") or ""),
                str(sale.get("DocumentItemId") or ""),
            )
            row = daily.setdefault(
                ident,
                dict(
                    DocumentDate=stamp,
                    DocumentNumber=text(sale.get("DocumentNumber")),
                    DocumentType=("فروش" if sale.get("DocumentType") == "Sale"
                                  else "برگشت از فروش" if sale.get("DocumentType") == "Return" else "سند دیگر"),
                    StockId=item["StockId"],
                    StockTitle=item["StockTitle"],
                    Category=item["Category"],
                    SedimentReason=item["SedimentReason"],
                    ReferenceCode=item["ItemCode"],
                    ReferenceTitle=item["ItemTitle"],
                    CustomerId=sale.get("CustomerId") or 0,
                    CustomerName=" ".join(
                        filter(
                            None,
                            [text(sale.get("CustomerName")), text(sale.get("CustomerLastName"))],
                        )
                    ),
                    ExpertGroup=expert,
                    NetQty=Decimal(0),
                    GrossSalesRial=Decimal(0),
                    DiscountRial=Decimal(0),
                    NetSalesRial=Decimal(0),
                ),
            )
            add_sale(row, sale["Quantity"], sale.get("NetPrice"), sale.get("GrossPrice"), sale.get("Discount"))
    award_sales = []
    award_start = SEDIMENT_BASELINE_DATE
    award_end = day(sediment_award_end or "2026-10-22")
    for item in sediment_award_baseline_items or []:
        ref = key(item.get("ItemCode"))
        if not ref or ref in excluded_sediment_sales:
            continue
        for sale in by_reference[ref]:
            stamp = day(sale["DocumentDate"])
            if not award_start <= stamp <= award_end or str(sale.get("StockId")) != str(item.get("StockId")):
                continue
            row = dict(
                DocumentDate=stamp,
                DocumentNumber=text(sale.get("DocumentNumber")),
                DocumentType=("فروش" if sale.get("DocumentType") == "Sale"
                              else "برگشت از فروش" if sale.get("DocumentType") == "Return" else "سند دیگر"),
                StockId=item["StockId"], StockTitle=item["StockTitle"], Category=item["Category"],
                SedimentReason=item["SedimentReason"], ExpertGroup=text(sale.get("CustomerGroupTitle")) or "بدون کارشناس/نیازمند تعیین گروه",
                CustomerId=sale.get("CustomerId") or 0,
                CustomerName=" ".join(filter(None, [text(sale.get("CustomerName")), text(sale.get("CustomerLastName"))])),
                ReferenceCode=item["ItemCode"], ReferenceTitle=item["ItemTitle"], NetQty=Decimal(0),
                GrossSalesRial=Decimal(0), DiscountRial=Decimal(0), NetSalesRial=Decimal(0),
            )
            add_sale(row, sale["Quantity"], sale.get("NetPrice"), sale.get("GrossPrice"), sale.get("Discount"))
            award_sales.append(row)
    return {
        "sediment": sediment,
        "targets": targets,
        "weekly": weekly_sales(daily.values(), first, end - timedelta(days=1)),
        "sediment_sales_daily": list(daily.values()),
        "sediment_award_sales": award_sales,
    }
