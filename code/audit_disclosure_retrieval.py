"""Compare page retrieval on original disclosures, not generated answers."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import unicodedata
from urllib.parse import urlsplit

from industry_evidence import Disclosure, search

ROOT = Path(__file__).resolve().parents[1]
CEILING = "2026-12-12"
CASES = (
    ("2026-04-25", (), "1.6T 光模块 生产 出货 送样", "1.6T 光模块", ("1225185699:1",), "product"),
    ("2026-10-24", (), "1.6T 光模块 量产 交付 放量", "1.6T 光模块", ("1225185699:1", "1225617676:1"), "product"),
    ("2026-12-10", (), "1.6T 光模块 样品 验证 量产 放量 出货", "1.6T 光模块",
     ("1225185699:1", "1225617676:1", "1225678180:1", "1225714602:14"), "product"),
    ("2026-12-10", (), "NPO 光模块 送样 验证 批量 出货", "NPO", ("1225678180:1", "1225714602:14"), "product"),
    ("2026-12-10", (), "公司 总体 在手 取得 订单", "公司总体订单", ("1225185699:2", "1225678180:1"), "orders"),
    ("2026-12-10", ("300502.SZ",), "股份 回购 已 回购股数 成交 总金额", "股份回购", ("1225678180:2",), "unindexed"),
    ("2026-12-10", ("300308.SZ",), "一季度 汇兑 损益 货币 折算", "汇兑损失", ("1225185699:2",), "unindexed"),
    ("2026-12-10", ("002902.SZ",), "400G 800G 光模块 小批量 出货", "400G/800G", ("1225714602:14",), "unindexed"),
)
TOKEN = re.compile(r"[a-z0-9]+(?:[.][a-z0-9]+)*|[\u3400-\u9fff]+", re.I)


def tokens(text):
    for part in TOKEN.findall(unicodedata.normalize("NFKC", text).casefold()):
        if "\u3400" <= part[0] <= "\u9fff":
            yield from part
            yield from (a + b for a, b in zip(part, part[1:]))
        else:
            yield part


def compact(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def ranked(query, pages):
    """Page BM25; k1=1.2, b=0.75, CJK uni-/bigrams plus ASCII units."""
    counts = {page: Counter(tokens(body)) for page, body in pages.items()}
    population = len(counts)
    if not population:
        return []
    lengths = {page: sum(c.values()) for page, c in counts.items()}
    average = sum(lengths.values()) / population or 1
    df = Counter(token for counter in counts.values() for token in counter)
    wanted = tuple(dict.fromkeys(tokens(query)))
    scores = {}
    for page, counter in counts.items():
        scale = 1.2 * (0.25 + 0.75 * lengths[page] / average)
        score = sum(math.log1p((population - df[t] + 0.5) / (df[t] + 0.5))
                    * counter[t] * 2.2 / (counter[t] + scale)
                    for t in wanted if counter[t])
        if score:
            scores[page] = score
    return sorted(scores, key=lambda page: (-scores[page], page))


def graph_hits(data, day, symbols, query, checked_pages):
    rows = search(data, day, CEILING, query, limit=12)
    if rows.total > len(rows.rows):
        raise ValueError("graph result truncated; cannot score this fixture")
    hits = []
    for row in rows.rows:
        if symbols and row.symbol not in symbols:
            continue
        page = f"{Path(urlsplit(row.url).path).stem}:{row.page}"
        if row.report_type and page not in checked_pages:
            raise ValueError(f"outside matched corpus: {page}")
        if page in checked_pages and page not in hits:
            hits.append(page)
    return hits


def measure(hits, needed):
    needed = set(needed)
    positions = [i for i, key in enumerate(hits, 1) if key in needed]
    return {"top5": hits[:5], "needed_retrieved_top5": sum(p <= 5 for p in positions),
            "pages_to_all": max(positions) if len(positions) == len(needed) else None}


def run(data, pdfs):
    records = [Disclosure.model_validate(row) for row in json.loads((data/"ai_atlas/disclosures.json").read_bytes())]
    docs, all_pages = {}, {}
    for r in records:
        if r.document in docs:
            continue
        path = pdfs / r.document
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        raw = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], timeout=60).decode("utf-8")
        pages = raw.split("\f")
        if pages[-1] == "":
            pages.pop()
        if not pages or not any(p.strip() for p in pages):
            raise ValueError(f"empty extraction: {path.name}")
        docs[r.document] = {"symbol": r.symbol, "available": r.available_at,
                            "pages": len(pages), "sha256": sha}
        for page, body in enumerate(pages, 1):
            all_pages[f"{path.stem}:{page}"] = body
    for row in records:
        key = f"{Path(row.document).stem}:{row.page}"
        if compact(row.quote) not in compact(all_pages[key]):
            # Layout order can interleave a neighboring column between lines of one cell.
            raw_page = subprocess.check_output(["pdftotext", "-raw", "-f", str(row.page), "-l", str(row.page),
                                                str(pdfs / row.document), "-"], timeout=30).decode("utf-8")
            if compact(row.quote) not in compact(raw_page):
                raise ValueError(f"quote not found on claimed PDF page: {key}, {row.target}, {row.relation}")

    results = []
    for day, symbols, bm, kg, needed, group in CASES:
        visible = {Path(name).stem for name, doc in docs.items() if doc["available"] <= day
                   and (not symbols or doc["symbol"] in symbols)}
        pages = {page: body for page, body in all_pages.items() if page.split(":")[0] in visible}
        if not set(needed) <= pages.keys():
            raise ValueError("gold reference outside authorized date or issuer subset")
        methods = [("bm25", ranked(bm, pages)),
                   ("graph", graph_hits(data, day, symbols, kg, pages))]
        scores = {key: measure(hits, needed) for key, hits in methods}
        results.append({"group": group, "as_of": day, "symbols": list(symbols), "graph_query": kg,
                        "bm25_query": bm, "corpus_pages": len(pages), "required_pages": list(needed), **scores})
    return {"protocol": "same-original-pdf-page-retrieval-v1", "documents": docs,
            "validated_quote_pointers": len(records), "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True, help="directory of the four original, unmodified PDFs")
    args = parser.parse_args()
    print(json.dumps(run(ROOT/"data", args.pdf_dir), ensure_ascii=False, indent=2))
