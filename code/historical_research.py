"""Screen a historical peer group and compare closes from the same sessions."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from filing_financials import filing_financials, reporting_period
from final_graph import EVIDENCE_DAYS, GraphHistory
from forecast_replay import ForecastReplay


FINANCIAL_METRICS = ("revenue", "parent_net_profit")


def historical_business_snapshot(data_dir: Path, ceiling: str, as_of: str, symbols: list[str]) -> dict:
    cutoff = date.fromisoformat(as_of).isoformat()
    if cutoff != as_of or cutoff > ceiling:
        raise ValueError("请提供当前研究时点或之前的日期，格式为 YYYY-MM-DD。")
    graph = GraphHistory.for_peer_research(data_dir)
    return graph.snapshot(cutoff, graph.resolve_symbols(symbols))


def historical_peer_review(graph: GraphHistory, market: ForecastReplay, category: str,
                           as_of: str, candidates: list[str] | None = None,
                           filing_evidence: dict[str, dict] | None = None, *, include_prices: bool = True) -> dict:
    category = category.strip()
    if category not in graph.categories:
        category = next((entry["id"] for entry in graph.categories.values() if entry["label"] == category), "")
    if not category:
        raise ValueError("请输入已登记的细分业务，如通用处理器、芯片封装与测试或液冷设备与系统。")
    symbols = list(graph.companies) if candidates is None else list(dict.fromkeys(candidates))
    if not symbols or any(symbol not in graph.companies for symbol in symbols):
        raise ValueError("请提供研究池内的证券代码。")
    # A research client can request the document-only join outside the price calendar.
    # Keep the requested date; never silently substitute a different market window.
    market_window = (market.closing_prices(as_of, symbols) if include_prices else
                     {"start_date": None, "end_date": None, "closes": dict.fromkeys(symbols)})
    evidence = graph.business_evidence(as_of, category, symbols)
    if filing_evidence:
        if not set(filing_evidence) <= set(symbols):
            raise ValueError("补充财报须属于本次候选公司。")
        evidence.update(filing_evidence)
    return compare_peer_closes(graph.companies, graph.categories[category]["label"], as_of, symbols, evidence, market_window)


def compare_peer_closes(companies, business, as_of, symbols, evidence, market_window):
    ranked = []
    for symbol, reference in evidence.items():
        prices = market_window["closes"][symbol]
        change = (prices[1] / prices[0] - 1) * 100 if prices is not None else None
        ranked.append({"symbol": symbol, "name": companies[symbol]["name"],
                       "five_day_change_pct": change, "evidence": reference})
    ranked.sort(key=lambda row: (row["five_day_change_pct"] is None,
                                 -(row["five_day_change_pct"] or 0), row["symbol"]))
    return {"as_of": as_of, "business": business,
            "candidate_count": len(symbols), "evidence_days": EVIDENCE_DAYS,
            "start_date": market_window["start_date"], "end_date": market_window["end_date"],
            "ranked": ranked, "without_evidence": [symbol for symbol in symbols if symbol not in evidence]}


def join_peer_financials(peers, period_end, find_report):
    by_margin, without_financials = [], []
    for peer in peers["ranked"]:
        symbol = peer["symbol"]
        report = find_report(symbol)
        values = {row["metric"]: row for row in report["values"]} if report else {}
        if any(metric not in values for metric in FINANCIAL_METRICS) or Decimal(values["revenue"]["amount_cny"]) <= 0:
            without_financials.append({**peer, "reason": "missing_values" if report else "period_unavailable"})
            continue
        revenue, profit = (Decimal(values[metric]["amount_cny"]) for metric in FINANCIAL_METRICS)
        margin = profit / revenue * 100
        statement = {key: report[key] for key in ("source_id", "title", "available_at", "period_end")}
        statement["values"] = {metric: values[metric] for metric in FINANCIAL_METRICS}
        by_margin.append((margin, {**peer, "statement": statement, "parent_margin_pct": round(float(margin), 6)}))
    by_margin.sort(key=lambda pair: (-pair[0], pair[1]["symbol"]))
    return {**peers, "period_end": period_end, "ranked": [row for _, row in by_margin],
            "without_financials": sorted(without_financials, key=lambda row: row["symbol"])}


def historical_peer_financial_review(data_dir: Path, ceiling: str, business: str, as_of: str,
                                     period_end: str, candidates: list[str] | None = None,
                                     *, graph: GraphHistory | None = None, include_prices: bool = True) -> dict:
    period_end = reporting_period(period_end)
    graph = graph if graph is not None else GraphHistory.for_peer_research(data_dir)
    peers = historical_peer_review(graph, ForecastReplay(data_dir, ceiling), business, as_of, candidates,
                                   include_prices=include_prices)

    def find_report(symbol):
        result = filing_financials(data_dir, symbol, as_of, 1, latest=ceiling, period_end=period_end)
        return next(iter(result["reports"]), None)

    return join_peer_financials(peers, period_end, find_report)
