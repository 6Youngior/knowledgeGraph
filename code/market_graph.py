"""Join dated filing evidence to listings and market observations without changing the frozen graph."""
import json
from pathlib import Path
from rotation import Rotation
from industry_study import add_evidence
from sector_network import add_sector_layers
from market_catalog import expanded_graph, directory

LISTING_SOURCES = {
    "688981.SH": "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12743750&stockid=688981",
    "688347.SH": "https://static.cninfo.com.cn/finalpage/2026-06-04/1225350027.PDF",
    "688385.SH": "https://www.sse.com.cn/disclosure/listedinfo/announcement/c/new/2024-09-10/688385_20240910_PPAT.pdf",
}


def market_graph(view: Rotation, category: str | None = None):
    day = view.days[-1]
    graph = expanded_graph(view.data)
    quotes, checks = {}, {}
    if day >= "2026-12-11":
        snapshot = directory(view.data, day)
        if snapshot["as_of"] == day:
            quotes = {r["symbol"]: r for r in snapshot["stocks"]}
            verified = json.loads((view.data / "market_check.json").read_text("utf8"))
            if verified["as_of"] == day:
                checks = verified["rows"]
    symbols = sorted(graph.companies)
    if category is not None:
        matches = [key for key, c in graph.categories.items() if category in (key, c["label"])]
        if len(matches) != 1:
            raise ValueError("请使用唯一业务名或类别 ID")
        category = matches[0]
        symbols = sorted(graph.business_evidence(day, category))
        if not symbols:
            raise ValueError("当日没有该业务的有效财报")
    base = graph.snapshot(day, symbols)
    edges = [e for e in base["edges"] if category is None or e["target"] == category]
    used = {n for e in edges for n in (e["source"], e["target"])}
    cited = {sid for e in edges for sid in e["source_ids"]}
    nodes = {n["id"]: n for n in base["nodes"] if n["id"] in used}
    sources = {s["id"]: s for s in base["sources"] if s["id"] in cited}
    flows = json.loads((view.data/"flows.json").read_text("utf8"))
    flows["series"].update(json.loads((view.data/"main_supplement.json").read_bytes()))
    agg = json.loads((view.data/"capital_snapshot.json").read_bytes())
    flows["windows"] = agg["main"] if day == agg["day"] else {}
    prices = json.loads((view.data/"rotation.json").read_text("utf8"))["series"]
    prices.update(json.loads((view.data/"market_prices_history.json").read_bytes())["series"])
    bars = view.expanded_prices()
    missing = []

    def link(parent, target, label, kind, relation, url, **props):
        sid = "src:" + target
        sources[sid] = dict(id=sid, url=url, title=label)
        nodes[target] = dict(id=target, label=label, type=kind, properties=props)
        edges.append(dict(id=f"{parent}->{target}", source=parent, target=target,
                          type=relation, source_ids=[sid], as_of=day))

    for a in symbols:
        issuer = "issuer:" + a
        if issuer not in nodes:
            continue
        for s in [a] + ([view.pairs[a]] if a in view.pairs else []):
            stock = "stock:" + s
            quote = prices[s]["url"] if s in prices else "https://qt.gtimg.cn/q="+s[-2:].lower()+s.split(".")[0]
            link(issuer, stock, s, "Stock", "LISTED_AS", LISTING_SOURCES.get(a, quote),
                 symbol=s, currency="CNY" if s == a else "HKD")
            if s in quotes:
                nodes[stock]["properties"].update(quotes[s])
                sources["src:"+stock]["quote_url"] = quote
            dates = sorted(bars.get(s, {}))
            if s in checks and "return_pct" in checks[s]:
                link(stock, f"return20:{s}:{day}", "20日涨跌", "Return", "HAS_RETURN", checks[s]["qfq_url"],
                     start=verified["start"], end=day, pct=checks[s]["return_pct"], provider="同花顺前复权")
            elif len(dates) >= 21 and dates[-1] == day:
                start = dates[-21]
                link(stock, f"return20:{s}:{day}", "20日涨跌", "Return", "HAS_RETURN", quote,
                     start=start, end=day, pct=100*(bars[s][day]/bars[s][start]-1),
                     provider="腾讯前复权" if prices[s]["field"]=="qfqday" else "腾讯普通日线")
            else:
                missing.append([s, "return20"])
            if s != a:
                continue
            source = flows["series"].get(s)
            days = view.days[-5:]
            if s not in flows["windows"] and (not source or not all(d in source["net"] for d in days)):
                missing.append([s, "flow5"])
    add_sector_layers(nodes, edges, sources, flows, view.days)
    if category is None:
        add_evidence(view,graph,nodes,edges,sources)
    meta = dict(view.meta, scope="扩展财报图谱，主力资金按窗口独立核验，空缺不补零")
    return dict(**meta, nodes=list(nodes.values()), edges=edges, sources=list(sources.values()),
                missing=missing, without_evidence=base["unmapped_symbols"], flow_snapshot=flows["snapshot"],
                basis="两地上市为静态映射。快照日A股用同花顺前复权，港股按各自交易日，资金流仅A股。财报按披露日回放。")


if __name__ == "__main__":
    data = Path(__file__).resolve().parents[1] / "data"
    print(json.dumps(market_graph(Rotation(data, "2026-12-11")), ensure_ascii=False, indent=2))
