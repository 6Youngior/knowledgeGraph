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
from industry_study import company_paths, events, load
from market_catalog import expanded_graph
from sector_network import sector_network
from rotation import Rotation


# The pinned Pi MCP client truncates the middle of output at 20 KiB.
# FastMCP renders dicts with indent=2; budget that wire text, not compact JSON.
MAX_BYTES = 19 * 1024


def _fits(value: dict) -> bool:
    return len(json.dumps(value, ensure_ascii=False, indent=2).encode()) <= MAX_BYTES


def _page(items: list, offset: int, limit: int, project) -> dict:
    """Pack complete rows and their sources; never chop the middle of a quote."""
    if type(offset) is not int or offset < 0:
        raise ValueError("偏移量须为非负整数。")
    rows = items[offset:offset + limit]
    while True:
        end = offset + len(rows)
        result = project(rows, end if end < len(items) else None)
        if _fits(result):
            return result
        if len(rows) <= 1:
            raise ValueError("单条资料过长，请缩小查询范围后再查。")
        rows.pop()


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
    result = {
        "status": "matched" if ranked else "not_found",
        "as_of": day, "requested_as_of": requested, "symbol": target,
        "name": companies[target]["name"], "business": selected,
        "categories": [{"category_id": c, "label": graph.categories[c]["label"]} for c in categories],
        "target_evidence": target_evidence,
        "total": len(ranked), "offset": offset,
        "basis": f"截至可用行情日 {day}，按最近 {EVIDENCE_DAYS} 天内双方财报披露的同类业务匹配。"
                 "按重合业务数降序、代码升序；不是收益排名、供货或订单关系。"
                 "未命中仅表示此口径下缺少共同业务证据；不代表公司没有相关业务。",
    }
    return _page(ranked, offset, limit, lambda rows, nxt: dict(result, peers=rows, next_offset=nxt))


def chain_page(view: Rotation, symbol: str, depth: int, since: str, path_offset: int,
               path_limit: int, include_low_confidence: bool, direct_offset: int) -> dict:
    """Keep path and one-hop pagination independent for high-degree companies."""
    if not 1 <= path_limit <= 500:
        raise ValueError("两跳数量须在 1 至 500 之间。")
    graph = company_paths(view, symbol, depth, since, path_offset, min(2, path_limit),
                          include_low_confidence)
    start = graph["symbol"]

    def edge(row):
        proof = {k: row[k] for k in ("source", "target", "source_name", "target_name", "type",
                                     "product", "quote", "reporter", "day", "title", "page",
                                     "url", "confidence")}
        return dict(proof, available_at=row["day"], basis=row.get("basis", "curated"))

    # Do not allow long lists of non-supply relations (e.g. competing firms in
    # an IPO filing) to push the actual upstream/downstream evidence off page 1.
    direct = sorted(graph["direct"], key=lambda r: (r["type"] != "SUPPLIES", r["confidence"] == "low"))
    paths = [dict(p, evidence=[edge(r) for r in p["evidence"]]) for p in graph["paths"]]

    def page(rows, nxt):
        ids = {start} | {s for p in paths for s in p["symbols"]}
        ids.update(r[k] for r in rows for k in ("source", "target"))
        shown = [r for r in rows if r["type"] == "SUPPLIES"]
        return dict(
            status="matched" if direct else "not_found",
            as_of=graph["as_of"], since=graph["since"], symbol=start,
            matched_hk_listing=graph["matched_hk_listing"],
            names={s: graph["names"][s] for s in sorted(ids)},
            direct=[edge(r) for r in rows], direct_total=len(direct),
            direct_offset=direct_offset, next_direct_offset=nxt,
            suppliers=[r["source"] for r in shown if r["target"] == start],
            customers=[r["target"] for r in shown if r["source"] == start],
            supplier_total=len(set(graph["suppliers"])), customer_total=len(set(graph["customers"])),
            paths=paths, path_total=graph["path_total"], path_offset=path_offset,
            next_path_offset=graph["next_path_offset"], include_low_confidence=include_low_confidence,
            basis="仅 SUPPLIES 按供应方→客户计；suppliers 和 customers 仅列本页，"
                  "direct_total 包含其他类型。rank 为前五名表，related 为关联交易表。"
                  + graph["basis"],
        )

    return _page(direct, direct_offset, 8, page)


def event_page(view: Rotation, symbol: str, kind: str, limit: int, offset: int) -> dict:
    """Look up an event as published; don't leak an as-yet incomplete return."""
    graph = expanded_graph(view.data)
    day = view.days[-1]
    query = symbol.strip().upper()
    # Some technology releases are filed under securities outside the
    # expanded A-share pool (e.g. 智谱). Resolve names only on companies
    # already returned by the dated event graph; never merge A/H prices.
    nodes = {n["id"]: n for n in load(view, "knowledge_graph.json")["nodes"]}
    rows = []
    for event in events(view, graph):
        if kind and event["kind"] != kind:
            continue
        hits = []
        for hit in event["companies"]:
            code = hit["symbol"]
            stock = nodes.get("stock:" + code, {})
            properties = stock.get("properties", {})
            issuer = nodes.get(properties.get("company_id"), {})
            name = graph.companies.get(code, {}).get("name") or properties.get("company_name", "")
            aliases = [code, code.split(".")[0], name, *stock.get("aliases", []), *issuer.get("aliases", [])]
            if query and not any(query == alias.upper() for alias in aliases):
                continue
            # A provider link can include the *archive's* later request end
            # date. Preserve observation dates/values, not the raw fetch URL.
            move = hit["move"]
            if move:
                move = {k: v for k, v in move.items() if k != "url"}
            hits.append(dict(hit, name=name or None, move=move))
        if not hits:
            continue
        row = dict(event, companies=hits, available_at=event["day"])
        if event["kind"] == "财报":
            row["quote"] = event["summary"]
            page = event["url"].partition("#page=")[2]
            if page.isdigit():
                row["page"] = int(page)
        rows.append(row)
    result = dict(status="matched" if rows else "not_found", as_of=day, total=len(rows), offset=offset,
                  basis="按公开日筛选；政策关联仅指当时已披露的相关业务，不代表入选。"
                        "财报只列每家公司最近一份。指定证券时仅展开匹配项，A/H 股行情不互换。"
                        "无结果仅表示截止日归档没有匹配记录。"
                        "观察为公开后首个交易日收盘起五日涨跌；窗口未完或缺价时为空，不代表因果。")
    return _page(rows, offset, limit, lambda batch, nxt: dict(result, events=batch, next_offset=nxt))


def sector_page(view: Rotation, category: str, window: int, overlap_offset: int) -> dict:
    """Preserve both sides of every displayed overlap and name missing flow data."""
    graph = expanded_graph(view.data)
    category = category_id(graph, category)
    network = sector_network(view, category, window)
    day = network["as_of"]
    members = network["members"]
    observations = graph.business_evidence(day, category, members)
    citations, filings = {}, {}
    for symbol, proof in observations.items():
        ref = f'{proof["source_id"]}:p{proof["page"]}'
        citations[symbol] = ref
        filings[ref] = dict(proof, id=ref, symbol=symbol)
    # The original sector tool includes filing references only for overlaps.
    # Preserve the full sector's own proofs even with no overlaps or no flows.
    extra = {}
    flow_sources = {}
    for source in network["sources"]:
        ref = source["id"]
        if "text" in source:
            extra[ref] = {k: v for k, v in source.items() if k != "text"}
            extra[ref]["quote"] = source["text"]
        else:
            flow_sources[ref] = source["url"]

    def page(rows, nxt):
        sources = dict(filings)
        for row in rows:
            for symbol, proof in row["citations"].items():
                for ids in proof.values():
                    for ref in ids:
                        sources[ref] = dict(extra[ref], symbol=symbol)
        return dict(
            as_of=day, category=category, label=network["label"], members=members,
            member_citations=citations, sources=list(sources.values()), overlaps=rows,
            overlap_total=len(network["overlaps"]), overlap_offset=overlap_offset,
            next_overlap_offset=nxt, window=window, flow=network["flow"],
            flow_sources=flow_sources,
            basis=network["basis"] + "净额仅统计有覆盖的成分；flow 为空表示归档没有对应窗口，不能当零。"
        )

    return _page(network["overlaps"], overlap_offset, 8, page)
