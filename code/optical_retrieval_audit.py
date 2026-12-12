"""Issuer-filtered full-PDF optical value-chain retrieval. No graph or model calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "optical_retrieval"
SYMBOLS = ("002281.SZ", "300308.SZ", "300394.SZ", "300502.SZ", "300570.SZ", "688498.SH")
AS_OF = "2026-04-25"
DEPTH = 3
# Same alternatives for every issuer. No issuer-specific answers in the query.
PRODUCT = re.compile(
    r"光(?:通信|通讯|传输)?(?:收发)?模块|光(?:模块)?代工|组装服务|"
    r"光(?:通信|通讯|电子|有源|无源)?器件|光零组件|光组件|光纤连接器|光芯片|激光器芯片")
BUSINESS = re.compile(r"主营业务|主要业务|主要产品|经营活动|专业从事|公司产品|公司主要|公司生产|本公司销售")
SALE = re.compile(r"销售|营业收入|批量出货|批量供货|量产交付|批量交付|供应商")
MAKE = re.compile(r"生产|量产|制造|封装|加工|研发")
GROUPS = (PRODUCT, BUSINESS, SALE, MAKE)


def rank(pages):
    """BM25 with synonymous phrases grouped by intent; rerank for local business evidence."""
    texts = [re.sub(r"\s+", "", p) for p in pages]
    if not texts:
        return []
    vectors = [[len(g.findall(t)) for g in GROUPS] for t in texts]
    n = len(texts)
    mean_length = max(1, sum(map(len, texts)) / n)
    weights = []
    for col in zip(*vectors):
        df = sum(f > 0 for f in col)
        weights.append(math.log1p((n - df + 0.5) / (df + 0.5)))
    scored = []
    for i, (t, v) in enumerate(zip(texts, vectors), 1):
        if not v[0]:
            continue
        norm = 1.2 * (0.25 + 0.75 * len(t) / mean_length)
        score = sum(w * f * 2.2 / (f + norm) for w, f in zip(weights, v))
        # Boost local product + business + sales signals rather than industry mentions.
        contexts = [t[max(0, m.start() - 80):m.end() + 80] for m in PRODUCT.finditer(t)]
        local = max(int(bool(BUSINESS.search(c))) + int(bool(SALE.search(c))) for c in contexts)
        scored.append((i, score * (1 + local)))
    return [page for page, _ in sorted(scored, key=lambda row: (-row[1], row[0]))]


def select(catalogue, as_of):
    cutoff = date.fromisoformat(as_of)
    selected = {}
    for d in catalogue:
        if (d["symbol"] not in SYMBOLS or not d["complete"] or d["version_status"] != "original_filing"
                or "2025年年度报告" not in d["title"] or "摘要" in d["title"]):
            continue
        if max(date.fromisoformat(d[k]) for k in ("published_at", "available_at")) > cutoff:
            continue
        if d["symbol"] in selected:
            raise ValueError("duplicate annual report: " + d["symbol"])
        selected[d["symbol"]] = d
    return selected


def read_pages(d, cache):
    import pymupdf

    digest = d["pdf_sha256"]
    if not re.fullmatch("[a-f0-9]{64}", digest) or d["id"] != "src:filing-" + digest[:24]:
        raise ValueError("invalid filing id")
    body = (cache / (digest + ".pdf")).read_bytes()
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError("PDF hash mismatch: " + d["id"])
    with pymupdf.open(stream=body, filetype="pdf") as pdf:
        pages = [p.get_text("text", sort=True) for p in pdf]
    text = "\n\n".join(p.strip() for p in pages).strip()
    if len(pages) != d["pages"] or hashlib.sha256(text.encode()).hexdigest() != d["text_sha256"]:
        raise ValueError("page count or text hash mismatch: " + d["id"])
    return pages


def summarize(rows, k):
    shown = [p for row in rows for p in row["top"][:k]]
    hits = sum(p["role"] != "unknown" for p in shown)
    costs = [next((i for i, p in enumerate(row["top"][:k], 1) if p["role"] != "unknown"),
                  None) for row in rows]
    covered = len(rows) - costs.count(None)
    return {"k": k, "pages_shown": len(shown), "supported_pages": hits,
            "insufficient_pages": len(shown) - hits,
            "page_precision": round(hits / len(shown), 4) if shown else None,
            "covered_issuers": covered, "unknown_issuers": len(rows) - covered,
            "issuer_coverage": round(covered / len(rows), 4) if rows else None,
            "pages_until_support_or_cap": sum(cost if cost else len(row["top"][:k])
                                              for cost, row in zip(costs, rows))}


def filings(catalogue):
    selected = select(catalogue, AS_OF)
    if set(selected) != set(SYMBOLS):
        raise ValueError("incomplete optical annual-report cohort")
    half, = [d for d in catalogue if d["symbol"] == "300394.SZ" and d["complete"]
             and d["version_status"] == "original_filing" and d["title"] == "2026年半年度报告"
             and max(date.fromisoformat(d[k]) for k in ("published_at", "available_at"))
             <= date(2026, 8, 19)]
    return [selected[s] for s in SYMBOLS] + [half]


def assembly_probe(pages):
    # A separate, explicitly targeted follow-up. No assumption that mentions prove a sale.
    targeted = re.compile(r"光模块(?:代工|组装服务|委托加工)|(?:代工|组装)光模块|光模块(?:OEM|ODM)", re.I)
    return [i for i, p in enumerate(pages, 1) if targeted.search(re.sub(r"\s+", "", p))]


def build(cache, *, fetch=False):
    catalogue = [json.loads(line) for line in (DATA / "corpus/documents.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    docs = filings(catalogue)
    if fetch:
        import httpx
        from restore_filing_corpus import download_pdf
        cache.mkdir(exist_ok=True, parents=True)
        with httpx.Client(timeout=60, follow_redirects=False) as client:
            for d in docs:
                if not (cache / (d["pdf_sha256"] + ".pdf")).exists():
                    download_pdf(client, d, cache)
    rows, probe = [], []
    for d in docs:
        pages = read_pages(d, cache)
        order = rank(pages)
        ref = {k: d[k] for k in ("symbol", "id", "available_at", "url", "pages")}
        if d["symbol"] == "300394.SZ":
            probe.append({**ref, "broad_top": order[:DEPTH], "assembly_mentions": assembly_probe(pages)})
        if date.fromisoformat(d["available_at"]) <= date.fromisoformat(AS_OF):
            rows.append({**ref, "top": order[:DEPTH]})

    # Only after retrieval: page sufficiency judgements, never features or query terms.
    labels = json.loads((OUT / "judgments.json").read_text(encoding="utf-8"))
    for row in rows:
        by_page = labels[row["id"]]
        if sorted(map(int, by_page)) != sorted(row["top"]):
            raise ValueError("review the changed page pool: " + row["id"])
        row["top"] = [{"page": p, **by_page[str(p)]} for p in row["top"]]
        for p in row["top"]:
            if p["role"] not in {"module", "component", "assembly", "chip", "unknown"} or not p["reason"]:
                raise ValueError("invalid page judgment")
    return {"scope": "issuer-filtered PDF page retrieval, not role prediction or model QA",
            "as_of": AS_OF, "annual_pages": sum(r["pages"] for r in rows),
            "summary": [summarize(rows, k) for k in range(1, DEPTH + 1)],
            "annual": rows, "post_hoc_assembly_probe_excluded_from_summary": probe}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-cache", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing originals from CNINFO")
    args = parser.parse_args()
    print(json.dumps(build(args.pdf_cache, fetch=args.fetch), indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
