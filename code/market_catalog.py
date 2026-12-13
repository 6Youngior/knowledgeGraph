"""Read-only securities directory and evidence overlay. No portfolio state on the server."""
from datetime import date
import json
from pathlib import Path
from final_graph import GraphHistory, peer_graph_payload


def links(symbol):
    code, market = symbol.split(".")
    hk = market == "HK"
    ticker = "HK"+code.lstrip("0").zfill(4) if hk else code
    root = "https://stockpage.10jqka.com.cn/"+ticker+"/"
    profile = "https://basic.10jqka.com.cn/"+ticker+"/"
    if hk:
        return {"行情与资金": root, "公司动态": profile}
    return {"行情": root, "概念题材": profile+"concept.html", "资金流向": root+"Funds/"}


def expanded_graph(data: Path):
    payload = peer_graph_payload(data)
    extra = json.loads((data / "market_disclosures.json").read_text("utf8"))
    for key in ("companies", "reports", "observations"):
        payload[key] = payload[key] + extra[key]
    for key, field in (("companies", "symbol"), ("reports", "id")):
        if len({r[field] for r in payload[key]}) != len(payload[key]):
            raise ValueError("扩展图谱有重复实体")
    return GraphHistory(payload)


def directory(data: Path, ceiling):
    raw = json.loads((data / "market_directory.json").read_text("utf8"))
    if date.fromisoformat(str(ceiling)) < date.fromisoformat(raw["as_of"]):
        raise ValueError("全市场自选只支持名录快照日及以后")
    check = json.loads((data / "market_check.json").read_text("utf8"))
    if check["as_of"] == raw["as_of"]:
        for stock in raw["stocks"]:
            row = check["rows"].get(stock["symbol"])
            if row:
                stock["check"] = dict(close=row["close"], day_pct=row["day_pct"], url=row["url"])
    return raw


def search_market(data, ceiling, query="", market="", industry="", symbols=None, offset=0, limit=30):
    raw = directory(data, ceiling)
    if market not in ("", "A", "HK") or not 1 <= limit <= 100 or offset < 0:
        raise ValueError("市场限 A 或 HK，offset 非负，limit 为 1 到 100")
    if symbols is not None and not 1 <= len(symbols) <= 100:
        raise ValueError("自选比对支持 1 到 100 个代码")
    wanted = {s.strip().upper() for s in symbols or []}
    matched = set()
    rows = []
    text = "".join(query.upper().split())
    for stock in raw["stocks"]:
        s = stock["symbol"]
        if wanted:
            hits = wanted.intersection((s, s.split(".")[0]))
            if not hits:
                continue
            matched.update(hits)
        m = "HK" if s.endswith(".HK") else "A"
        if (market and m != market) or (industry and industry != stock["industry"]):
            continue
        if text.isdigit() and len(text) in (5, 6):
            if s.split(".")[0] != text:
                continue
        elif text not in "".join((s+stock["name"]+stock["industry"]+stock["board"]).upper().split()):
            continue
        rows.append(stock)
    selected = [dict(r,links=links(r["symbol"])) for r in rows[offset:offset+limit]]
    from capital import load_capital, attach_quotes, stock_metrics, archived_main
    cap=load_capital(data,ceiling)
    attach_quotes(selected,cap['main'],raw['as_of'])
    stock_metrics(selected,cap,archived_main(data,ceiling))
    return dict(as_of=raw["as_of"], total=len(rows), stocks=selected, capital_notes=cap['notes'],
                next_offset=offset+limit if offset+limit < len(rows) else None,
                unknown=sorted(wanted-matched), source="腾讯行情快照、东方财富行业分类",
                edges=[dict(source="stock:"+r["symbol"], type="CLASSIFIED_IN",
                            **({"url":r["industry_source"], "report_date":r["industry_report"]} if "industry_source" in r else {}),
                            target="industry:"+("HK" if r["symbol"].endswith(".HK") else "A")+":"+r["industry"])
                       for r in selected if r["industry"] != "未分类"] +
                      [dict(source="stock:"+r['symbol'], type={'margin':'HAS_MARGIN_NET',
                            'main':'HAS_MAIN_NET','south':'HAS_SOUTHBOUND_CHANGE_ESTIMATE'}[key],
                            target=f"{key}:{r['symbol']}:{obs['day']}", properties=obs)
                       for r in selected for key,obs in r['capital'].items()])


def explorer(data: Path, ceiling, *, compact: bool = False):
    from market_graph import market_graph
    from rotation import Rotation
    from industry_study import rotation_study
    raw = directory(data, ceiling)
    for stock in raw["stocks"]:
        stock["links"] = links(stock["symbol"])
    view = Rotation(data, ceiling, raw["as_of"])
    raw["graph"] = market_graph(view)
    raw["rotation"] = rotation_study(view)
    raw["expanded_rotation"] = rotation_study(view, "expanded")
    from capital import panel, attach_quotes, load_capital, values, BASIS
    if compact:
        capital = load_capital(data, ceiling)
        capital["basis"] = BASIS
        for kind in ("margin", "south"):
            day, recent = values(capital, kind, 5)
            block = capital[kind]
            capital[kind] = dict(days=block["days"], recent5=recent, recent_day=day,
                                 covered=sum(bool(row and row[-1]) for row in block["series"].values()))
        # Quotes and market observations share the same cutoff; send raw
        # margin/southbound history only when an analysis view is opened.
        raw["capital"] = capital
    else:
        raw["capital"] = panel(data, ceiling, raw["stocks"], expanded_graph(data))
    attach_quotes(raw["stocks"],raw["capital"]["main"],raw["as_of"])
    return raw


def capital_details(data: Path, ceiling):
    from capital import panel
    capital = panel(data, ceiling, directory(data, ceiling)["stocks"], expanded_graph(data))
    return dict(margin=capital["margin"], south=capital["south"], as_of=capital["as_of"])
