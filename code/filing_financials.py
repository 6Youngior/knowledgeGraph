"""Point-in-time financial facts from the original consolidated statements."""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path


SCHEMA_VERSION = "filing-financials-v1"
FILE = Path("final_graph/filing_financials.json")
METRICS = {
    "revenue": ("营业收入", "income"),
    "operating_cost": ("营业成本", "income"),
    "research_expense": ("研发费用", "income"),
    "operating_profit": ("营业利润", "income"),
    "parent_net_profit": ("归母净利润", "income"),
    "total_assets": ("资产总计", "balance"),
    "total_liabilities": ("负债合计", "balance"),
    "operating_cash_flow": ("经营活动现金流量净额", "cashflow"),
}
STATEMENTS = {"income": "合并利润表", "balance": "合并资产负债表", "cashflow": "合并现金流量表"}


@lru_cache(maxsize=4)
def _load(path: Path, modified: int, size: int) -> dict:
    payload = json.loads(path.read_bytes())
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("不支持的财报财务数据版本")
    return payload


def reporting_period(value: str) -> str:
    period = date.fromisoformat(value)
    if period.isoformat() != value or (period.month, period.day) not in {(6, 30), (12, 31)}:
        raise ValueError("报告期末须为 YYYY-06-30 或 YYYY-12-31。")
    return value


def statement_view(entry: dict) -> dict:
    values = []
    for metric, (label, statement) in METRICS.items():
        fact = entry["values"].get(metric)
        if fact is None:
            continue
        heading = entry["statements"][statement]
        values.append({"metric": metric, "label": label, **fact, "url": f"{entry['url']}#page={fact['page']}",
                       "statement": STATEMENTS[statement], "unit": heading["unit"],
                       "unit_page": heading["unit_page"], "unit_quote": heading["unit_quote"],
                       "column_page": heading["column_page"], "column_quote": heading["column_quote"]})
    return {**{key: value for key, value in entry.items() if key not in {"values", "statements"}}, "values": values}


def filing_financials(data_dir: Path, symbol: str, as_of: str, periods: int, *, latest: str, period_end: str | None = None) -> dict:
    """Return whole annual or half-year statements available by a disclosure date."""
    cutoff = date.fromisoformat(as_of).isoformat()
    if cutoff != as_of or cutoff > latest:
        raise ValueError("研究日期须使用 YYYY-MM-DD，且不晚于当前研究快照。")
    if type(periods) is not int or not 1 <= periods <= 8:
        raise ValueError("报告期数量应在 1—8 之间")
    if period_end is not None:
        reporting_period(period_end)
    wanted = symbol.strip().upper()
    path = (data_dir / FILE).resolve()
    result = {"as_of": cutoff, "symbol": wanted, "reports": [], "archive_available": path.is_file()}
    if not result["archive_available"]:
        return result
    stamp = path.stat()
    known = {}
    for report in _load(path, stamp.st_mtime_ns, stamp.st_size)["reports"]:
        if report["symbol"] != wanted or report["available_at"] > cutoff:
            continue
        key = report["period_end"]
        if period_end is not None and key != period_end:
            continue
        previous = known.get(key)
        if previous is None or (report["available_at"], report["source_id"]) > (previous["available_at"], previous["source_id"]):
            known[key] = report

    result["reports"] = [statement_view(known[period]) for period in sorted(known, reverse=True)[:periods]]
    return result
