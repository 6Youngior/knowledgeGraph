"""Rebuild the research graph with reviewed citations from the original filings."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from filing_archive import archive_directory
from final_benchmark import archive, load_json, sha256
from final_graph import GraphHistory
from final_graph_extract import ROOT, checked_pages


DATA = ROOT / "data/final_graph"
METHOD = "reviewed_original_filing"


def expanded_payload(base_path: Path, review_path: Path, corpus: Path) -> dict:
    base = load_json(base_path)
    review = load_json(review_path)
    if sha256(base_path) != review["base_graph_sha256"]:
        raise ValueError("补录引文与原图谱版本不一致。")

    graph = GraphHistory(base)
    sources = archive(corpus, set(graph.companies))
    if len(sources) != base["stats"]["input_reports"]:
        raise ValueError("请使用与原图谱一致的财报归档。")
    reports = dict(graph.reports)
    evidence = list(base["observations"])
    seen = {(row["source_id"], row["category_id"]) for row in evidence}
    pages = {}

    for row in review["observations"]:
        source_id, category, page, quote = (row[field] for field in ("source_id", "category_id", "page", "quote"))
        key = (source_id, category)
        if key in seen or source_id not in sources or category not in graph.categories:
            raise ValueError(f"补录关系重复或来源、业务类别未知：{source_id} {category}")
        folder, report = sources[source_id]
        if source_id not in pages:
            pages[source_id] = dict(checked_pages(folder, report))
        if type(page) is not int or len(quote.strip()) < 8 or quote not in pages[source_id].get(page, ""):
            raise ValueError(f"引文与财报原页不一致：{source_id} 第 {page} 页")
        recorded = {field: report[field] for field in (
            "id", "symbol", "title", "url", "published_at", "available_at", "version_status", "pdf_sha256", "text_sha256",
        )}
        if reports.setdefault(source_id, recorded) != recorded:
            raise ValueError(f"归档元数据与原图谱不一致：{source_id}")
        seen.add(key)
        evidence.append({
            "symbol": report["symbol"], "category_id": category, "available_at": report["available_at"],
            "source_id": source_id, "page": page, "quote": quote,
            "url": report["url"].split("#", 1)[0] + f"#page={page}", "method": METHOD,
        })

    expanded = {
        **base,
        "reports": sorted(reports.values(), key=lambda row: (row["available_at"], row["id"])),
        "observations": sorted(evidence, key=lambda row: (row["available_at"], row["source_id"], row["category_id"])),
        "reviewed_supplement_sha256": sha256(review_path),
        "base_graph_sha256": review["base_graph_sha256"],
        "stats": {
            **base["stats"],
            "used_reports": len(reports),
            "companies_with_evidence": len({row["symbol"] for row in evidence}),
            "distinct_relationships": len({(row["symbol"], row["category_id"]) for row in evidence}),
            "dated_observations": len(evidence),
            "observations_by_year": dict(sorted(Counter(row["available_at"][:4] for row in evidence).items())),
            "observations_by_rule": dict(sorted(Counter(row["method"] for row in evidence).items())),
        },
    }
    GraphHistory(expanded)
    return expanded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=DATA / "graph.json")
    parser.add_argument("--review", type=Path, default=DATA / "reviewed_supplement.json")
    parser.add_argument("--corpus", type=Path, default=archive_directory(ROOT))
    parser.add_argument("--output", type=Path, default=DATA / "research_graph.json")
    args = parser.parse_args()
    graph = expanded_payload(args.base, args.review, args.corpus)
    args.output.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(graph["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
