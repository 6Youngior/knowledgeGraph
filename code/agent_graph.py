"""Small, dated projections of the market graph for an Agent's context window.

The evidence is selected by the same graph and date rules as the research
tools.  In particular an upstream customer, a point-in-time price correlation
or a company mentioned alongside another is not a business peer.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from final_graph import EVIDENCE_DAYS
from market_catalog import expanded_graph
from rotation import Rotation


def _page(items: list, offset: int, limit: int, budget: int) -> tuple[list, int | None]:
    """Keep whole evidence rows; a truncation must never look like end of data."""
    if type(offset) is not int or offset < 0:
        raise ValueError("偏移量须为非负整数。")
    result = []
    for item in items[offset:offset + limit]:
        size = len(json.dumps(item, ensure_ascii=False).encode())
        if size > budget:
            if not result:
                raise ValueError("单条资料过长，请缩小业务范围后再查。")
            break
        budget -= size
        result.append(item)
    end = offset + len(result)
    return result, end if end < len(items) else None


def _normalized(value: str) -> str:
    return "".join(value.split()).casefold()


def category_id(graph, business: str) -> str:
    """Resolve an exact identifier or label; do not turn a typo into all peers."""
    key = _normalized(business)
    matches = [c for c, row in graph.categories.items()
               if key in (_normalized(c), _normalized(row["label"]))]
    if len(matches) != 1:
        raise ValueError("请使用准确业务名或类别 ID，例如 ai-chip、AI 加速芯片。")
    return matches[0]


def peer_evidence(data_dir: Path, ceiling: str, symbol: str, as_of: str = "latest",
                  business: str = "", limit: int = 8, offset: int = 0) -> dict:
    """Return a reproducible peer set at the same price cutoff as a new forecast."""
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError("单页支持 1 至 12 家同行。")
    requested = str(ceiling) if as_of == "latest" else as_of
    if date.fromisoformat(requested).isoformat() != requested:
        raise ValueError("研究日期须使用 YYYY-MM-DD。")
    day = Rotation(data_dir, ceiling, as_of).days[-1]
    graph = expanded_graph(data_dir)
    target, = graph.resolve_symbols([symbol])
    categories = sorted(graph.categories_at(day, [target]).get(target, ()))
    selected = category_id(graph, business) if business else None
    companies = graph.companies

    def evidence(code, cat, proof):
        return dict(symbol=code, name=companies[code]["name"], category_id=cat, **proof)

    target_evidence = []
    candidates = {}
    for cat in categories:
        if selected is not None and cat != selected:
            continue
        labels = graph.business_evidence(day, cat)
        target_proof = evidence(target, cat, labels[target])
        target_evidence.append(target_proof)
        for peer, peer_proof in labels.items():
            if peer == target:
                continue
            row = candidates.setdefault(peer, dict(symbol=peer, name=companies[peer]["name"], shared=[]))
            row["shared"].append(dict(category_id=cat, label=graph.categories[cat]["label"],
                                      target_evidence=target_proof,
                                      peer_evidence=evidence(peer, cat, peer_proof)))
    ranked = sorted(candidates.values(), key=lambda r: (-len(r["shared"]), r["symbol"]))
    peers, next_offset = _page(ranked, offset, limit, 18000)
    return {
        "status": "matched" if ranked else "not_found",
        "as_of": day, "requested_as_of": requested, "symbol": target,
        "name": companies[target]["name"], "business": selected,
        "categories": [{"category_id": c, "label": graph.categories[c]["label"]} for c in categories],
        "target_evidence": target_evidence,
        "peers": peers, "total": len(ranked), "offset": offset, "next_offset": next_offset,
        "basis": f"截至可用行情日 {day}，按最近 {EVIDENCE_DAYS} 天内双方财报披露的同类业务匹配。"
                 "按重合业务数降序、代码升序；不是收益排名、供货或订单关系。"
                 "未命中仅表示此口径下缺少共同业务证据；不代表公司没有相关业务。",
    }
