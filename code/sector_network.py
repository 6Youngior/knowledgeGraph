"""Undirected business overlap and windowed net-flow observations, never transfers."""
from collections import defaultdict
from itertools import combinations


def add_sector_layers(nodes, edges, sources, flows, calendar):
    """Materialize each business pair once and retain both filings for every shared issuer."""
    membership = defaultdict(dict)
    for e in edges:
        if e["type"] == "DISCLOSES_BUSINESS":
            membership[e["target"]][nodes[e["source"]]["properties"]["symbol"]] = e
    day = calendar[-1]
    for a, b in combinations(sorted(membership), 2):
        common = sorted(membership[a].keys() & membership[b].keys())
        if not common:
            continue
        citations = {s: {c: membership[c][s]["source_ids"] for c in (a, b)} for s in common}
        refs = sorted({sid for pair in citations.values() for ids in pair.values() for sid in ids})
        edges.append(dict(id=f"overlap:{a}:{b}", type="SHARES_ISSUERS", source=a, target=b,
                          directed=False, as_of=day, symbols=common, source_ids=refs,
                          citations=citations, union_count=len(membership[a].keys() | membership[b].keys())))

    for window in (1, 5, 10, 20):
        days = calendar[-window:]
        eligible = {}
        daily = {}
        windows = flows.get("windows", {})
        for symbol in sorted(flows["series"].keys() | windows.keys()):
            stock = "stock:"+symbol
            series = flows["series"].get(symbol, {})
            if stock not in nodes:
                continue
            if all(d in series.get("net", {}) for d in days):
                daily[symbol] = [series["net"][d] for d in days]
            if symbol in windows and window in (1,5,10):
                total = windows[symbol][(1,5,10).index(window)]
                url = "https://data.eastmoney.com/zjlx/"+symbol[:6]+".html"
                provider = "东方财富"
            elif symbol in daily:
                total = sum(daily[symbol])
                url, provider = series["url"], series.get("provider", "东方财富")
            else:
                continue
            target = f"flow{window}:{symbol}:{day}"
            sid = "src:"+target
            if target not in nodes:
                sources[sid] = dict(id=sid, url=url, title=f"{symbol} {provider}主力净额")
                nodes[target] = dict(id=target, label=f"{window}日主力净额", type="FundFlow",
                                     properties=dict(start=days[0], end=day, cny=total))
                edges.append(dict(id=f"{stock}->{target}", source=stock, target=target,
                                  type="HAS_FLOW", as_of=day, source_ids=[sid]))
            nodes[target]["properties"]["window"] = window
            eligible[symbol] = total
        for sector, members in membership.items():
            present = sorted(members.keys() & eligible.keys())
            if not present:
                continue
            by_symbol = {s: eligible[s] for s in present}
            target = f"sector-flow:{sector}:{window}:{day}"
            props = dict(window=window, start=days[0], end=day, dates=days, members=len(members),
                         covered=len(present), missing=sorted(members.keys()-eligible.keys()),
                         net_cny=sum(by_symbol.values()), by_symbol_cny=by_symbol,
                         daily_cny=None)
            if all(s in daily for s in present):
                props["daily_cny"] = [sum(daily[s][i] for s in present) for i in range(window)]
                props["rounding_cny"] = sum(props["daily_cny"]) - props["net_cny"]
                for s in present:
                    if "provider" in flows["series"][s]:
                        ref = "daily:"+s
                        sources[ref] = dict(id=ref, url=flows["series"][s]["url"],
                                            title=flows["series"][s]["provider"]+"逐日分项")
                        props.setdefault("daily_refs", []).append(ref)
            nodes[target] = dict(id=target, type="SectorFlow", label=f"{window}日已覆盖样本净额", properties=props)
            refs = set(props.get("daily_refs", []))
            for s in present:
                source = f"flow{window}:{s}:{day}"
                evidence = ["src:"+source, *members[s]["source_ids"]]
                refs.update(evidence)
                edges.append(dict(id=f"{source}->{target}", source=source, target=target,
                                  type="INCLUDED_IN", as_of=day, source_ids=evidence))
            edges.append(dict(id=f"{sector}->{target}", source=sector, target=target,
                              type="HAS_SECTOR_FLOW", as_of=day, source_ids=sorted(refs)))


def sector_network(view, category, window):
    from market_graph import market_graph
    if window not in (1, 5, 10, 20):
        raise ValueError("窗口支持 1、5、10、20 个交易日")
    graph = market_graph(view)
    nodes = {n["id"]: n for n in graph["nodes"]}
    sector = next((k for k, n in nodes.items() if n["type"] == "Product" and category in (k,n["label"])),None)
    if not sector:
        raise ValueError("该日没有目标业务的有效财报")
    links, sources = [], set()
    for e in graph["edges"]:
        if e["type"] != "SHARES_ISSUERS" or sector not in (e["source"],e["target"]):
            continue
        other = e["source"] if sector == e["target"] else e["target"]
        sources.update(e["source_ids"])
        links.append(dict(category=other, label=nodes[other]["label"], shared=e["symbols"],
                          citations=e["citations"], union_count=e["union_count"]))
    day = graph["price_as_of"]
    flow = nodes.get(f"sector-flow:{sector}:{window}:{day}",{}).get("properties")
    if flow:
        sources.update(flow.get("daily_refs", []))
        sources.update("src:flow"+str(window)+":"+s+":"+day for s in flow["by_symbol_cny"])
    members = {nodes[e["source"]]["properties"]["symbol"]: nodes[e["source"]]["label"]
               for e in graph["edges"] if e["type"]=="DISCLOSES_BUSINESS" and e["target"]==sector}
    return dict(as_of=day, category=sector, label=nodes[sector]["label"], members=members,
                overlaps=sorted(links,key=lambda r:-len(r["shared"])), window=window, flow=flow,
                sources=[s for s in graph["sources"] if s["id"] in sources],
                basis="同一公司披露两项业务形成无向关联。快照日1/5/10日用东方财富区间值，20日按有完整记录的成分逐日加总，准上市转引数据精度为百元，板块重叠勿相加，不能推断资金转移。")
