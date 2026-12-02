"""Restricted, read-only access to a single benchmark cutoff's filing pages."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False, idempotentHint=True)


def normalized(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def serve(payload: dict) -> None:
    reports = payload["reports"]
    page_index = {
        sid: [(page, text, normalized(text)) for page, text in filing["pages"].items()]
        for sid, filing in reports.items()
    }
    archive = FastMCP("benchmark_filings")

    @archive.tool(annotations=READ_ONLY)
    def list_filings(symbols: list[str]) -> list[dict]:
        """List the filed documents available for these stock codes at the fixed cutoff."""
        wanted = set(symbols)
        return [filing["meta"] for filing in reports.values() if filing["meta"]["symbol"] in wanted]

    @archive.tool(annotations=READ_ONLY)
    def search_filings(symbols: list[str], terms: list[str], limit_per_stock: int = 5) -> list[dict]:
        """Find literal terms in the public filings. Results carry a document ID, PDF page, and excerpt."""
        if not 1 <= len(symbols) <= 18 or not 1 <= len(terms) <= 12 or not 1 <= limit_per_stock <= 8:
            raise ValueError("Use one to 18 stock codes, one to 12 search terms, and one to eight results per stock.")
        needles = list(dict.fromkeys(normalized(term) for term in terms))
        if any(len(term) < 2 or len(term) > 60 for term in needles):
            raise ValueError("Each search term must contain two to 60 characters.")
        hits = {symbol: [] for symbol in symbols}
        expression = re.compile("|".join(re.escape(term) for term in sorted(needles, key=len, reverse=True)), re.IGNORECASE)
        for sid, filing in reports.items():
            meta = filing["meta"]
            symbol = meta["symbol"]
            if symbol not in hits:
                continue
            for page, text, packed in page_index[sid]:
                score = sum(term in packed for term in needles)
                if not score:
                    continue
                display = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()
                matches = list(expression.finditer(display))
                index = matches[0].start() if matches else 0
                if matches:
                    index = max(matches, key=lambda match: len(match[0])).start()
                quote = display[max(0, index - 78): index + 188]
                hits[symbol].append((score, meta["available_at"], -int(page), sid, quote))
        return [{"source_id": sid, "symbol": symbol, "available_at": day, "page": -page, "quote": quote}
                for symbol, rows in hits.items()
                for _, day, page, sid, quote in sorted(rows, reverse=True)[:limit_per_stock]]

    @archive.tool(annotations=READ_ONLY)
    def read_filing_page(source_id: str, page: int) -> dict:
        """Read a specific, numbered page from this snapshot's filing archive."""
        entry = reports.get(source_id, {})
        text = entry.get("pages", {}).get(str(page))
        if text is None:
            raise ValueError("This page is not in the supplied snapshot.")
        return {**entry["meta"], "page": page, "text": text[:10000]}

    archive.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    options = parser.parse_args()
    serve(json.loads(options.archive.read_bytes()))
