"""Cross-company research over dated graph facts and a common market sample.

Business matches require explicit graph relations. Universe segment labels are
display metadata and never stand in for extracted business evidence.
"""
from __future__ import annotations

import math
from pathlib import Path

from graph_store import normalized, read_json
from research_tools import ResearchTools
from quant_tools import QuantResearch
from market_analytics import MarketAnalytics


BUSINESS_TERMS = {
    "cpu": ["cpu", "中央处理器"],
    "gpu": ["gpu", "图形处理器"],
    "光模块": ["光模块", "光收发模块", "光通信收发模块"],
    "光互联": ["光模块", "光收发", "光通信", "光器件", "光芯片"],
}
SORTS = {"name", "return_20d", "return_60d", "volatility_annualized", "model_score"}


def matches_business(label, needle, terms):
    value = normalized(label)
    if needle == "cpu":
        return value.endswith("cpu") or "cpu芯片" in value or "中央处理器" in value
    if needle == "gpu":
        return value.endswith("gpu") or "gpu芯片" in value or "图形处理器" in value
    return any(term in value for term in terms)


class StockResearch:
    def __init__(self, directory: Path, as_of=None, *, research=None):
        self.directory = Path(directory)
        self.research = research or ResearchTools(self.directory, as_of)
        self.as_of = self.research.as_of
        self.market = MarketAnalytics(self.directory / "research_market", self.as_of)
        universe = read_json(self.directory / "universe.json", {})
        self.universe_date = universe.get("generated_at", "9999-12-31")
        self.securities = {s["symbol"]: s for s in universe.get("securities", []) if s.get("market") == "A"}
        # Identity resolution uses exact verified names, aliases or ticker.
        # A raw node supplies identity only; business facts always come from
        # the already date-filtered research view below.
        raw = read_json(self.directory / "knowledge_graph.json", {})
        index = {}
        tickers = {}
        for node in raw.get("nodes", []):
            if node.get("type") != "Company":
                continue
            for name in [node["label"], *node.get("aliases", [])]:
                index.setdefault(normalized(name), set()).add(node["id"])
            ticker = node.get("properties", {}).get("ticker")
            if ticker:
                tickers.setdefault(ticker, set()).add(node["id"])
        self.company_ids = {}
        for symbol, security in self.securities.items():
            candidates = set(tickers.get(symbol, set()))
            for name in [security["name"], *security.get("aliases", [])]:
                candidates.update(index.get(normalized(name), set()))
            if len(candidates) == 1:
                candidate = next(iter(candidates))
                if candidate in self.research.store.nodes:
                    self.company_ids[symbol] = candidate

    def _business(self, symbol):
        company_id = self.company_ids.get(symbol)
        products, industries, evidence = {}, {}, []
        seen = set()
        for edge in self.research.store.edges.values():
            if edge["source"] != company_id or edge["type"] not in {"PRODUCES", "BELONGS_TO"}:
                continue
            target = self.research.store.nodes[edge["target"]]
            item = {"id": target["id"], "label": target["label"]}
            (products if target["type"] == "Product" else industries)[target["id"]] = item
            for record in edge["evidence_records"]:
                for sid in record["source_ids"]:
                    key = (sid, record["evidence"])
                    if key in seen:
                        continue
                    seen.add(key)
                    source = self.research.sources[sid]
                    evidence.append({"source_id": sid, "title": source.get("title", ""),
                                     "url": source.get("url", ""), "page": source.get("page"),
                                     "published_at": source.get("published_at", ""),
                                     "available_at": record["disclosed_at"],
                                     "quote": record["evidence"], "relation": edge["type"],
                                     "target_id": target["id"]})
        return company_id, list(products.values()), list(industries.values()), evidence

    def screen(self, query="", sort_by="return_20d", limit=40):
        if not isinstance(query, str) or len(query) > 100:
            raise ValueError("业务关键词最多 100 个字符")
        if sort_by not in SORTS:
            raise ValueError("不支持的排序指标")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("返回数量应在 1—50 之间")
        result = {"as_of": self.as_of, "found": False, "query": query.strip(),
                  "sort_by": sort_by, "universe_size": 0, "matched_count": 0,
                  "graph_covered": 0, "market_as_of": None, "available_at": None, "rows": []}
        if self.as_of < self.universe_date:
            return result
        needle = normalized(query)
        terms = [normalized(t) for t in BUSINESS_TERMS.get(needle, [query])]
        market_info = self.market.overview()
        metrics = self.market.stock_metrics(lookback=60)
        by_symbol = {row["symbol"]: row for row in metrics}
        quant = QuantResearch(self.directory / "quant/baseline.json", self.as_of).analyze("ranking", 50)
        rankings = {r["symbol"]: r for r in quant.get("ranking", [])}
        rows, covered = [], 0
        for symbol, security in self.securities.items():
            company_id, products, industries, evidence = self._business(symbol)
            has_business = bool(products or industries)
            covered += has_business
            matched = [p for p in products
                       if needle and matches_business(p["label"], needle, terms)]
            matched_industries = [p for p in industries
                                  if needle and any(t in normalized(p["label"]) for t in terms)]
            name_match = needle and (needle in normalized(security["name"]) or needle in normalized(symbol))
            if needle and not (matched or matched_industries or name_match):
                continue
            rank = rankings.get(symbol, {})
            metric = by_symbol.get(symbol, {})
            rows.append({"symbol": symbol, "name": security["name"], "segment": security.get("segment", ""),
                         "company_id": company_id, "graph_covered": has_business,
                         "matched_products": matched if needle and not name_match else products,
                         "matched_industries": matched_industries,
                         "products": products, "industries": industries, "evidence": evidence,
                         "metrics": {key: metric.get(key) for key in
                                     ("return_20d", "return_60d", "volatility_annualized", "max_drawdown", "observations", "missing_sessions", "start", "end")},
                         "model_score": rank.get("score"), "model_rank": rank.get("rank")})
        def sort_key(row):
            if sort_by == "name":
                return (row["name"], row["symbol"])
            value = row.get("model_score") if sort_by == "model_score" else row["metrics"].get(sort_by)
            if value is None or not math.isfinite(value):
                return (True, 0, row["symbol"])
            return (False, value if sort_by == "volatility_annualized" else -value, row["symbol"])
        rows.sort(key=sort_key)
        return {**result, "found": True, "universe_size": len(self.securities),
                "matched_count": len(rows), "graph_covered": covered,
                "market_as_of": market_info.get("market_as_of"), "available_at": market_info.get("available_at"),
                "market_available": market_info.get("found", False),
                "rows": rows[:limit],
                "note": "业务筛选基于已审核图谱关系；未入图不代表公司没有该业务。行情为当前前复权快照，涨跌幅是历史表现，模型得分是独立量价排序。"}

    def portfolio(self, symbols, weights=None, lookback=60):
        result = self.market.portfolio(symbols, weights, lookback)
        if not result.get("found"):
            return result
        products, holdings = {}, []
        for symbol, weight in zip(result["symbols"], result["weights"]):
            _, businesses, _, _ = self._business(symbol)
            holdings.append({"symbol": symbol, "name": self.securities.get(symbol, {}).get("name", symbol),
                             "weight": weight, "products": businesses})
            if weight <= 0:
                continue
            for product in businesses:
                group = products.setdefault(product["id"], {"product_id": product["id"], "label": product["label"],
                                                           "symbols": [], "weight": 0})
                group["symbols"].append(symbol)
                group["weight"] += weight
        overlap = sorted((p for p in products.values() if len(p["symbols"]) > 1),
                         key=lambda p: (-p["weight"], p["label"]))
        return {**result, "holdings": holdings, "business_overlap": overlap,
                "business_note": "相同产品表示组合存在共同业务；权重为相关持仓权重之和，不是收入占比。无记录的业务不参与重叠计算。"}

    def business_graph(self, query="", symbols=None, *, historical=False):
        if symbols is not None:
            if (not isinstance(symbols, list) or not 1 <= len(symbols) <= 20
                    or any(not isinstance(s, str) or s not in self.securities for s in symbols)
                    or len(set(symbols)) != len(symbols)):
                raise ValueError("请选择 1—20 个不重复的股票代码")
            selected = symbols
        else:
            selected = [r["symbol"] for r in self.screen(query, "name", 50)["rows"]]
        if self.as_of < self.universe_date and not (historical and symbols is not None):
            selected = []
        mapped = [s for s in selected if s in self.company_ids]
        company_ids = {self.company_ids[s] for s in mapped[:12]}
        nodes, edges = {}, []
        truncated = len(mapped) > 12
        for edge in sorted(self.research.store.edges.values(), key=lambda e: e["id"]):
            if edge["source"] not in company_ids or edge["type"] not in {"PRODUCES", "BELONGS_TO"}:
                continue
            endpoints = {edge["source"], edge["target"]}
            if len(set(nodes) | endpoints) > 120:
                truncated = True
                continue
            for nid in endpoints:
                nodes[nid] = self.research.store.nodes[nid]
            edges.append(edge)
        source_ids = {sid for e in edges for sid in e["source_ids"]}
        return {"as_of": self.as_of, "nodes": list(nodes.values()), "edges": edges,
                "sources": [{k: source.get(k) for k in ("id", "title", "url", "published_at", "text")}
                            for sid, source in self.research.sources.items() if sid in source_ids],
                "securities": [{"symbol": s, "name": self.securities[s]["name"], "company_id": self.company_ids[s]}
                               for s in mapped[:12] if self.company_ids[s] in nodes],
                "requested_count": len(selected),
                "unmapped_symbols": [s for s in selected if s not in self.company_ids],
                "truncated": truncated}
