"""As-of views of business relationships backed by original company filings."""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable


SCHEMA_VERSION = "filing-business-graph-v1"
EVIDENCE_DAYS = 550
PEER_DISCLOSURES = "peer_disclosures.json"
INDUSTRY_REFRESH = "industry_refresh.json"


def _day(value: date | str) -> str:
    result = date.fromisoformat(str(value)).isoformat()
    if str(value) != result:
        raise ValueError("研究日期须使用 YYYY-MM-DD")
    return result


def peer_graph_payload(data_dir: Path, *, include_refresh: bool = True) -> dict:
    from graph_lineage import merged_course, read_overlay
    folder = data_dir / "final_graph"
    research = folder / "research_graph.json"
    encoded = (research if research.is_file() else folder / "graph.json").read_bytes()
    base = json.loads(encoded)
    overlays = (PEER_DISCLOSURES, INDUSTRY_REFRESH) if include_refresh else (PEER_DISCLOSURES,)
    reports, observations = list(base["reports"]), list(base["observations"])
    # Older Windows clones may keep CRLF from before .gitattributes was added.
    # Accept only newline normalization; any actual archive change must mismatch.
    base_sha = hashlib.sha256(encoded.replace(b"\r\n", b"\n")).hexdigest()
    for overlay in overlays:
        update_path = folder / overlay
        if not update_path.is_file():
            continue
        new = read_overlay(update_path, base)
        if base_sha != new["base_graph_sha256"]:
            raise ValueError("新披露与研究图谱版本不一致。")
        reports.extend(new["reports"])
        observations.extend(new["observations"])
    if (len({row["id"] for row in reports}) != len(reports) or
            len({(row["source_id"], row["category_id"]) for row in observations}) != len(observations)):
        raise ValueError("新披露包含重复的报告或业务观察。")
    return merged_course(base, reports, observations)

class GraphHistory:
    """Business memberships estimated from filings available at each cutoff.

    Each company can belong to several leaf business categories. The latest
    supporting disclosure stays eligible for EVIDENCE_DAYS. Expiry marks a
    lack of recent evidence rather than an assertion that the business ended.
    """

    def __init__(self, payload: dict):
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("不支持的财报业务图谱版本")
        self.companies = {row["symbol"]: row for row in payload["companies"]}
        self.categories = {row["id"]: row for row in payload["categories"]}
        self.reports = {row["id"]: row for row in payload["reports"]}
        grouping = defaultdict(list)
        for row in payload["observations"]:
            if row["symbol"] not in self.companies or row["category_id"] not in self.categories:
                raise ValueError("业务观察未关联有效公司或类别")
            source = self.reports[row["source_id"]]
            if row["available_at"] != source["available_at"] or row["symbol"] != source["symbol"]:
                raise ValueError("业务观察和财报的时点或证券不一致")
            grouping[(row["symbol"], row["category_id"])].append(row)
        self._histories = {}
        for key, rows in grouping.items():
            rows.sort(key=lambda row: (row["available_at"], row["source_id"]))
            self._histories[key] = ([row["available_at"] for row in rows], rows)

    @classmethod
    def from_file(cls, path: Path | str) -> GraphHistory:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def for_peer_research(cls, data_dir: Path, *, include_refresh: bool = True) -> GraphHistory:
        return cls(peer_graph_payload(data_dir, include_refresh=include_refresh))

    def resolve_symbols(self, stocks: list[str]) -> list[str]:
        """Resolve exact company names and full or exchange-free security codes."""
        if not 1 <= len(stocks) <= 12:
            raise ValueError("一次查询支持 1 至 12 只股票")
        aliases = {alias: symbol for symbol, company in self.companies.items()
                   for alias in (symbol, symbol.split(".")[0], company["name"].upper())}
        symbols = []
        for stock in stocks:
            symbol = aliases.get(stock.strip().upper())
            if symbol is None:
                raise ValueError(f"{stock[:40]} 不在 AI 股票研究池内，请核对简称或代码")
            symbols.append(symbol)
        return list(dict.fromkeys(symbols))

    def _visible(self, as_of: date | str, symbols: Iterable[str] | None = None):
        end = _day(as_of)
        start = (date.fromisoformat(end) - timedelta(days=EVIDENCE_DAYS)).isoformat()
        wanted = self.companies if symbols is None else set(symbols)
        for (symbol, category_id), (days, rows) in self._histories.items():
            if symbol not in wanted:
                continue
            index = bisect_right(days, end) - 1
            if index >= 0 and days[index] >= start:
                yield symbol, category_id, rows[index]

    def categories_at(self, as_of: date | str, symbols: Iterable[str] | None = None) -> dict[str, set[str]]:
        """Non-empty leaf memberships known on the requested day, keyed by ticker."""
        memberships = defaultdict(set)
        for symbol, category_id, _ in self._visible(as_of, symbols):
            memberships[symbol].add(category_id)
        return dict(memberships)

    def business_evidence(self, as_of: date | str, category_id: str,
                          symbols: Iterable[str] | None = None) -> dict[str, dict]:
        """Return the latest eligible original filing for each matching issuer."""
        selected = {}
        for symbol, category, row in self._visible(as_of, symbols):
            if category != category_id:
                continue
            report = self.reports[row["source_id"]]
            selected[symbol] = {
                "source_id": report["id"], "title": report["title"], "url": row["url"],
                "available_at": report["available_at"], "published_at": report["published_at"],
                "page": row["page"], "quote": row["quote"],
            }
        return selected

    def snapshot(self, as_of: date | str, symbols: Iterable[str] | None = None) -> dict:
        cutoff = _day(as_of)
        requested = list(dict.fromkeys(symbols)) if symbols is not None else list(self.companies)
        nodes, edges, sources = {}, [], {}
        for symbol, category_id, row in self._visible(cutoff, requested):
            issuer = self.companies[symbol]
            category = self.categories[category_id]
            source = self.reports[row["source_id"]]
            company_id = f"issuer:{symbol}"
            cite_id = f"{source['id']}:p{row['page']}"
            nodes[company_id] = {"id": company_id, "label": issuer["name"], "type": "Company",
                                 "properties": {"symbol": symbol}}
            nodes[category_id] = {"id": category_id, "label": category["label"], "type": "Product",
                                  "properties": {"group": category["group"], "group_label": category["group_label"]}}
            evidence = sources.setdefault(cite_id, {
                "id": cite_id, "title": source["title"], "url": row["url"],
                "published_at": source["published_at"], "available_at": source["available_at"],
                "page": row["page"], "text": row["quote"],
            })
            if row["quote"] not in evidence["text"]:
                evidence["text"] += "\n" + row["quote"]
            edges.append({
                "id": f"{company_id}->{category_id}", "source": company_id, "target": category_id,
                "type": "DISCLOSES_BUSINESS", "label": "披露经营业务",
                "disclosed_at": source["published_at"], "available_at": row["available_at"],
                "evidence": row["quote"], "source_ids": [cite_id],
            })
        covered = [symbol for symbol in requested if f"issuer:{symbol}" in nodes]
        return {
            "as_of": cutoff,
            "nodes": list(nodes.values()), "edges": edges, "sources": list(sources.values()),
            "timeline": sorted({row["available_at"] for row in self.reports.values()
                                if row["available_at"] <= cutoff and row["symbol"] in requested}),
            "coverage": {"requested": len(requested), "covered": len(covered), "evidence_days": EVIDENCE_DAYS},
            "securities": [{**self.companies[symbol], "company_id": f"issuer:{symbol}"} for symbol in covered],
            "unmapped_symbols": [symbol for symbol in requested if symbol not in covered],
            "requested_count": len(requested), "truncated": False,
        }


def load_business_graph(path: Path | str, as_of: date | str, symbols: Iterable[str] | None = None) -> dict:
    return GraphHistory.from_file(path).snapshot(as_of, symbols)
