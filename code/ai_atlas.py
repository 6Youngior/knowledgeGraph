"""Read-only evidence atlas. Never a universe or input to price, rank or training code."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import re
from urllib.parse import urlsplit

from final_graph import GraphHistory

SCOPES = ("a_pool", "a_reference", "hk_reference", "unmapped")
SCOPE_NOTE = ("按披露日展示。研究池沿用 550 天业务证据窗；池外仅列历史披露，不参与排名或训练。"
              "每家最多关联一只参考证券，未映射不等于未上市。业务关系不证明订单或收益。")
HOSTS = {"static.cninfo.com.cn", "www.hkexnews.hk", "www1.hkexnews.hk", "www.huaweicloud.com",
         "seed.bytedance.com", "huggingface.co", "www.alibabagroup.com", "static.www.tencent.com",
         "www.sse.com.cn", "www.minimax.cn", "z.ai", "www.mthreads.com", "cloud.baidu.com",
         "api-docs.deepseek.com"}


def _day(day):
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("研究日期须使用 YYYY-MM-DD")
    return day


def _source(ref, day, sources, quote=None):
    if ref.startswith("src:"):
        source = sources[ref]
        if quote and quote not in source["text"]:
            raise ValueError("摘录与原文不一致")
        ref = source["url"]
        day = max(day or "", _day(source["published_at"][:10]))
    parts = urlsplit(ref)
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise ValueError("来源不是已核对的原始披露站点")
    if parts.netloc.endswith("hkexnews.hk") or parts.netloc == "static.cninfo.com.cn":
        match = re.search(r"/(?:sehk/|finalpage/)(\d{4})[-/](\d{2})-?(\d{2})/", parts.path)
        if not match or _day("-".join(match.groups())) > _day(day):
            raise ValueError("可见日早于文件归档日期")
    return ref, _day(day)


def _company(name, symbol, scope, proof, verified, edges):
    exchange = None
    if symbol is not None:
        if not re.fullmatch(r"(?:6\d{5}\.SH|[03]\d{5}\.SZ|\d{5}\.HK)", symbol):
            raise ValueError("证券代码格式错误")
        exchange = {"SH": "SSE", "SZ": "SZSE", "HK": "HKEX"}[symbol.split(".")[1]]
    market = None if not symbol else "HK" if exchange == "HKEX" else "A"
    return dict(name=name, symbol=symbol, market=market, exchange=exchange, scope=scope,
                security_url=proof, symbol_verified_at=verified, edges=edges)


def atlas(data_dir: Path, cutoff: str) -> dict:
    """Historical product disclosures plus eligible business edges from the fixed pool."""
    _day(cutoff)
    data_dir = Path(data_dir)
    graph = GraphHistory.for_peer_research(data_dir)
    sources = {s["id"]: s for s in json.loads((data_dir / "sources.json").read_text(encoding="utf-8"))}
    refs = json.loads((data_dir / "ai_atlas/references.json").read_text(encoding="utf-8"))
    seen = set(graph.companies)
    names = {r["name"] for r in graph.companies.values()}
    companies = []
    for row in refs:
        name, symbol = row["name"], row["symbol"]
        if name in names or (symbol and symbol in seen):
            raise ValueError("重复公司或证券")
        names.add(name)
        proof = verified = None
        scope = "unmapped"
        if symbol is not None:
            seen.add(symbol)
            scope = "hk_reference" if symbol.endswith(".HK") else "a_reference"
            proof, verified = _source(row["security_url"], row.get("security_date"), sources)
        url, day = _source(row["url"], row.get("available_at"), sources, row["quote"])
        if day > cutoff or (verified and verified > cutoff):
            continue
        edge = {key: row[key] for key in ("target", "relation", "quote")}
        edge.update(url=url, available_at=day)
        companies.append(_company(name, symbol, scope, proof, verified, [edge]))

    pool = {}
    for category, info in graph.categories.items():
        for symbol, ev in graph.business_evidence(cutoff, category).items():
            edge = {key: ev[key] for key in ("url", "quote", "available_at")}
            _source(edge["url"], edge["available_at"], sources)
            edge.update(target=info["label"], relation="业务披露", title=ev["title"])
            pool.setdefault(symbol, []).append(edge)
    for symbol, edges in pool.items():
        edges.sort(key=lambda e: e["available_at"], reverse=True)
        companies.append(_company(graph.companies[symbol]["name"], symbol, "a_pool",
                                  edges[0]["url"].split("#")[0], edges[0]["available_at"], edges))
    counts = {key: sum(c["scope"] == key for c in companies) for key in SCOPES}
    return {"as_of": cutoff, "scope": SCOPE_NOTE, "counts": counts, "companies": companies}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    print(json.dumps(atlas(Path(__file__).resolve().parents[1] / "data", args.as_of), ensure_ascii=False, indent=2))
