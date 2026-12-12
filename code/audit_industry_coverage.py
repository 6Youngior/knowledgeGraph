"""Reproduce a scoped, point-in-time audit of the domestic AI A-share research pool."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from final_graph import EVIDENCE_DAYS, GraphHistory, peer_graph_payload

ROOT = Path(__file__).resolve().parents[1]


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def audit_coverage(data_dir: Path, at: str | None = None) -> dict:
    pool = _read(data_dir / "universe.json")
    market = _read(data_dir / "final_forecast/history.json")
    finance = _read(data_dir / "final_graph/filing_financials.json")
    graph = peer_graph_payload(data_dir)
    history = GraphHistory(graph)
    cutoff = at or market["market_as_of"]
    if date.fromisoformat(cutoff).isoformat() != cutoff:
        raise ValueError("研究日期须使用 YYYY-MM-DD")
    if cutoff > market["market_as_of"]:
        raise ValueError(f"联合覆盖审计最晚为行情归档日 {market['market_as_of']}")

    names = {r["symbol"]: r["name"] for r in pool["securities"]
             if r["market"] == "A" and r["collection"] == "A_primary"}
    if set(names) != set(history.companies):
        raise ValueError("A 股研究池与业务图谱的公司集合不一致")
    active = history.categories_at(cutoff)
    leaves = defaultdict(set)
    for ticker, categories in active.items():
        for category in categories:
            leaves[category].add(ticker)
    prior_observations = [r for r in graph["observations"] if r["available_at"] <= cutoff]
    source_ids = {r["source_id"] for r in prior_observations}
    latest = {}
    for r in prior_observations:
        symbol = r["symbol"]
        latest[symbol] = max(latest.get(symbol, ""), r["available_at"])
    groups = defaultdict(list)
    for category, metadata in sorted(history.categories.items()):
        groups[metadata["group_label"]].append({
            "id": category, "business": metadata["label"],
            "members": [{"symbol": s, "name": names[s]} for s in sorted(leaves[category])],
        })
    groups = [{"group": group, "businesses": businesses} for group, businesses in sorted(groups.items())]
    periods = {}
    for report in finance["reports"]:
        if report["available_at"] <= cutoff and report["symbol"] in names:
            period = report["period_end"]
            symbols = periods.setdefault(period, set())
            comparable = {"revenue", "parent_net_profit"} <= report["values"].keys()
            if comparable:
                symbols.add(report["symbol"])
    price_count = {
        symbol: sum(1 for day, close in market["series"].get(symbol, [])
                    if day <= cutoff and type(close) in (int, float) and close > 0)
        for symbol in names
    }
    return {
        "as_of": cutoff,
        "scope": "固定、人工选定的国内 AI 产业链 A 股研究样本，不是全行业普查或历史成分股。",
        "research_universe_published_at": pool["generated_at"],
        "pool_size": len(names),
        "evidence_window_days": EVIDENCE_DAYS,
        "issuers_with_visible_business": len(active),
        "historical_observations_visible_by_date": len(prior_observations),
        "evidence_bearing_reports_visible_by_date": len(source_ids),
        "active_edges": sum(map(len, active.values())),
        "defined_leaf_businesses": len(history.categories),
        "leaf_businesses_with_evidence": sum(bool(leaves[category]) for category in history.categories),
        "leaf_businesses_with_two_or_more_peers": sum(len(leaves[category]) >= 2 for category in history.categories),
        "empty_leaf_businesses": [r["business"] for g in groups for r in g["businesses"] if not r["members"]],
        "issuers_without_current_evidence": [
            {"symbol": s, "name": names[s], "last_evidence_available_at": latest.get(s)}
            for s in sorted(set(names) - set(active))
        ],
        "recent_financial_periods": [{"period_end": k, "issuers_with_revenue_and_parent_profit": len(v)}
                                      for k, v in sorted(periods.items(), reverse=True)[:4]],
        "market_issuers_with_at_least_one_close": sum(count > 0 for count in price_count.values()),
        "market_stock_days": sum(price_count.values()),
        "market_adjustment": market["adjustment"],
        "groups": groups,
        "limits": ["证据过期或缺失不表示公司没有这项业务。",
                   "数据覆盖不是 RAG 准确率，也不能证明量化策略盈利。",
                   "较早快照使用今日选定的研究样本和较新整理的词表；行情使用归档时的前复权版本。"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--as-of", help="按研究日冻结 YYYY-MM-DD；默认取可复核的归档行情日")
    args = parser.parse_args()
    print(json.dumps(audit_coverage(args.data_dir, args.as_of), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
