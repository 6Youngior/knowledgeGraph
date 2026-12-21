"""Read point-in-time disclosure text for graph evidence and gaps."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from final_benchmark import archive, limits
from final_graph_extract import checked_pages


def normalized(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def archive_directory(workspace: Path) -> Path:
    frozen = workspace / ".fingraph/reproduction/filings"
    if any(frozen.glob("*/documents.jsonl")):
        return frozen
    bundled = workspace / "data/corpus"
    if (bundled / "reports/documents.jsonl").is_file():
        return bundled
    return workspace / ".fingraph/corpus"


def filing_snapshot(corpus, symbols, as_of):
    start, end = limits(as_of)
    reports = {}
    for sid, (directory, record) in sorted(archive(corpus, symbols).items()):
        if start <= record["available_at"] <= end:
            reports[sid] = {
                "meta": {"source_id": sid, "symbol": record["symbol"], "title": record["title"],
                         "available_at": record["available_at"], "published_at": record["published_at"],
                         "url": record["url"].split("#", 1)[0], "page_count": record["pages"]},
                "pages": {str(page): text for page, text in checked_pages(directory, record)},
            }
    return reports


class FilingArchive:
    def __init__(self, reports: dict):
        self.reports = reports
        self.page_index = None

    def list_filings(self, symbols: list[str]) -> list[dict]:
        """List the filed documents available for these stock codes at the fixed cutoff."""
        wanted = set(symbols)
        return [filing["meta"] for filing in self.reports.values() if filing["meta"]["symbol"] in wanted]

    def search_filings(self, symbols: list[str], terms: list[str], limit_per_stock: int = 5) -> list[dict]:
        """Find literal terms in the public filings. Results carry a document ID, PDF page, and excerpt."""
        if not 1 <= len(symbols) <= 18 or not 1 <= len(terms) <= 12 or not 1 <= limit_per_stock <= 8:
            raise ValueError("Use one to 18 stock codes, one to 12 search terms, and one to eight results per stock.")
        needles = list(dict.fromkeys(normalized(term) for term in terms))
        if any(len(term) < 2 or len(term) > 60 for term in needles):
            raise ValueError("Each search term must contain two to 60 characters.")
        if self.page_index is None:
            self.page_index = {
                sid: [(page, text, normalized(text)) for page, text in filing["pages"].items()]
                for sid, filing in self.reports.items()
            }
        hits = {symbol: [] for symbol in symbols}
        expression = re.compile("|".join(re.escape(term) for term in sorted(needles, key=len, reverse=True)), re.IGNORECASE)
        for sid, filing in self.reports.items():
            meta = filing["meta"]
            symbol = meta["symbol"]
            if symbol not in hits:
                continue
            for page, text, packed in self.page_index[sid]:
                score = sum(term in packed for term in needles)
                if not score:
                    continue
                display = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()
                matches = list(expression.finditer(display))
                index = max(matches, key=lambda match: len(match[0])).start() if matches else 0
                quote = display[max(0, index - 78): index + 188]
                hits[symbol].append((score, meta["available_at"], -int(page), sid, quote))
        return [{"source_id": sid, "symbol": symbol, "available_at": day, "page": -page, "quote": quote}
                for symbol, rows in hits.items()
                for _, day, page, sid, quote in sorted(rows, reverse=True)[:limit_per_stock]]

    def read_filing_page(self, source_id: str, page: int) -> dict:
        """Read a specific, numbered page from this snapshot's filing archive."""
        entry = self.reports.get(source_id, {})
        text = entry.get("pages", {}).get(str(page))
        if text is None:
            raise ValueError("This page is not in the supplied snapshot.")
        return {**entry["meta"], "page": page, "text": text[:10000]}

    def check_citation(self, symbol: str, source_id: str, page: int, quote: str) -> dict:
        entry = self.reports.get(source_id)
        original = entry["pages"].get(str(page), "") if entry else ""
        excerpt = normalized(quote)
        if not entry or entry["meta"]["symbol"] != symbol or len(excerpt) < 8 or excerpt not in normalized(original):
            raise ValueError(f"{symbol} 的引文无法在所选历史日期的该财报页核对。")
        return {**entry["meta"], "page": page, "quote": quote, "url": entry["meta"]["url"] + f"#page={page}"}
