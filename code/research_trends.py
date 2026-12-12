"""Point-in-time comparison of separately disclosed, same-period consolidated statements."""
from datetime import date
from decimal import Decimal, InvalidOperation

from filing_financials import filing_financials, reporting_period


def change(current, prior):
    if current is None or prior is None or prior <= 0:
        return None
    return round(float((current / prior - 1) * 100), 6)


def margin(revenue, profit):
    return profit / revenue * 100 if revenue is not None and revenue > 0 and profit is not None else None


def profit_state(current, prior):
    if current is None or prior is None:
        return "缺可比净利润"
    if prior == 0:
        return "同期为零"
    if prior > 0:
        return "由盈转亏" if current < 0 else "同期盈利"
    if current >= 0:
        return "扭亏为盈" if current > 0 else "亏损转持平"
    return "亏损收窄" if current > prior else "亏损扩大" if current < prior else "亏损持平"


def filing_trend(data_dir, cutoff, companies, symbols, period_end, cite):
    if not isinstance(period_end, str) or reporting_period(period_end) > cutoff or not 1 <= len(symbols) <= 3:
        raise ValueError("仅比较一到三家公司的同期年报或中报")
    period = date.fromisoformat(period_end)
    previous = period.replace(year=period.year - 1).isoformat()
    rows = []
    for symbol in symbols:
        filings = []
        pairs = []
        for day in (period_end, previous):
            reports = filing_financials(data_dir, symbol, cutoff, 1, latest=cutoff, period_end=day)["reports"]
            record = {"period_end": day, "available_at": None, "revenue": None, "parent_net_profit": None}
            amounts = {}
            if reports:
                report = reports[0]
                if report["period_end"] != day or not day <= report["available_at"] <= cutoff:
                    raise ValueError("报告期或可见日不匹配")
                record["available_at"] = report["available_at"]
                for fact in report["values"]:
                    key = fact["metric"]
                    if key not in ("revenue", "parent_net_profit"):
                        continue
                    try:
                        value = Decimal(fact["amount_cny"])
                    except InvalidOperation:
                        raise ValueError("报表金额无效") from None
                    if not value.is_finite():
                        raise ValueError("报表金额无效")
                    amounts[key] = value
                    record[key] = {"amount_cny": str(value), "source": cite(symbol, {**report, **fact})}
            pairs.append((amounts.get("revenue"), amounts.get("parent_net_profit")))
            filings.append(record)
        (rev, profit), (rev0, profit0) = pairs
        rate, rate0 = margin(rev, profit), margin(rev0, profit0)
        rows.append({"symbol": symbol, "name": companies[symbol]["name"], "filings": filings,
                     "revenue_yoy_pct": change(rev, rev0), "profit_yoy_pct": change(profit, profit0),
                     "profit_state": profit_state(profit, profit0),
                     "margin_delta_pp": round(float(rate - rate0), 6) if None not in (rate, rate0) else None})
    return {"as_of": cutoff, "period_end": period_end, "prior_period_end": previous, "rows": rows,
            "basis": "同为中报或同为年报，按两次独立披露的合并报表比较，未追溯重述。同期基数非正不算增速，归母净利率变化按百分点。"}
