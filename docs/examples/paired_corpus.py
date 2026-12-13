"""The Pi ablation's local MCP surface: one point-in-time corpus and two tool sets."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))

import disclosure_search
import industry_evidence


ARMS = {
    "text": ("search_disclosure_pages",),
    "graph": ("search_disclosure_pages", "search_industry_evidence", "read_industry_evidence"),
}
MAX_CALLS = 5


def build_server(data: Path, day: str, arm: str):
    """Construct a fresh server per arm. No unbounded atlas search or whole-repo reads."""
    server = FastMCP("FinGraph")
    if day != date.fromisoformat(day).isoformat() or arm not in ARMS:
        raise ValueError("Invalid case date or arm")
    remaining = MAX_CALLS

    def charge():
        nonlocal remaining
        if remaining <= 0:
            raise ValueError("研究工具已达次数上限。")
        remaining -= 1

    @server.tool()
    def search_disclosure_pages(symbol: str, query: str) -> dict:
        """按完整证券代码、关键词查本研究日已公开的公告正文，最多 3 页。"""
        charge()
        return disclosure_search.search(data, day, day, symbol, query, limit=3).model_dump()

    if arm == "text":
        return server

    # These are precisely the disclosures used by the matching BM25 index.
    # Don't give away hand-written interpretations ("meaning") or evaluation keys.
    catalog = disclosure_search.manifest(data)
    rows = []
    for item in json.loads((data / "ai_atlas/disclosures.json").read_bytes()):
        record = industry_evidence.Disclosure.model_validate(item)
        if record.document in catalog and record.available_at <= day:
            fields = record.as_evidence(set()).model_dump(exclude={"meaning", "scope"})
            rows.append(fields)
    rows.sort(key=lambda r: r["available_at"], reverse=True)

    def result(found):
        return {"as_of": day, "status": "matched" if found else "not_found", "rows": found[:3]}

    @server.tool()
    def search_industry_evidence(symbol: str, query: str = "") -> dict:
        """按完整证券代码和可选产品或关系关键词查可见关系与原文，最多 3 条。"""
        charge()
        key = industry_evidence._norm(query)
        return result([row for row in rows if row["symbol"] == symbol and
                       any(key in industry_evidence._norm(row[k]) for k in ("target", "relation"))])

    @server.tool()
    def read_industry_evidence(evidence_id: str) -> dict:
        """按检索结果里的证据编号复核单条关系。"""
        charge()
        return result([row for row in rows if row["evidence_id"] == evidence_id])

    return server


if __name__ == "__main__":
    directory, cutoff, mode = sys.argv[1:]
    build_server(Path(directory), cutoff, mode).run(transport="stdio")
