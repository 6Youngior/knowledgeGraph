"""Screen a historical peer group and compare closes from the same sessions."""
from __future__ import annotations

from final_graph import EVIDENCE_DAYS, GraphHistory
from forecast_replay import ForecastReplay


def historical_peer_review(graph: GraphHistory, market: ForecastReplay, category: str,
                           as_of: str, candidates: list[str] | None = None,
                           filing_evidence: dict[str, dict] | None = None) -> dict:
    category = category.strip()
    if category not in graph.categories:
        category = next((entry["id"] for entry in graph.categories.values() if entry["label"] == category), "")
    if not category:
        raise ValueError("请输入已登记的细分业务，如通用处理器、芯片封装与测试或液冷设备与系统。")
    symbols = list(graph.companies) if candidates is None else list(dict.fromkeys(candidates))
    if not symbols or any(symbol not in graph.companies for symbol in symbols):
        raise ValueError("请提供研究池内的证券代码。")
    market_window = market.closing_prices(as_of, symbols)
    evidence = graph.business_evidence(as_of, category, symbols)
    if filing_evidence:
        if not set(filing_evidence) <= set(symbols):
            raise ValueError("补充财报须属于本次候选公司。")
        evidence.update(filing_evidence)
    ranked = []
    for symbol, reference in evidence.items():
        prices = market_window["closes"][symbol]
        change = (prices[1] / prices[0] - 1) * 100 if prices is not None else None
        ranked.append({"symbol": symbol, "name": graph.companies[symbol]["name"],
                       "five_day_change_pct": change, "evidence": reference})
    ranked.sort(key=lambda row: (row["five_day_change_pct"] is None,
                                 -(row["five_day_change_pct"] or 0), row["symbol"]))
    return {"as_of": as_of, "business": graph.categories[category]["label"],
            "candidate_count": len(symbols), "evidence_days": EVIDENCE_DAYS,
            "start_date": market_window["start_date"], "end_date": market_window["end_date"],
            "ranked": ranked, "without_evidence": [symbol for symbol in symbols if symbol not in evidence]}
