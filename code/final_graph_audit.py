"""Validate archived graph citations and score a frozen page-level reference set."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from final_graph import GraphHistory
from final_graph_extract import ROOT, candidates, checked_pages, compact, read_jsonl


def audit(graph_path: Path, corpus_root: Path, reference_path: Path) -> dict:
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    history = GraphHistory(graph)
    reference = json.loads(reference_path.read_text(encoding="utf-8"))["cases"]
    prepared = {}
    for source in sorted(corpus_root.glob("*/documents.jsonl")):
        for row in read_jsonl(source):
            if row.get("complete") and row.get("version_status") == "original_filing":
                prepared.setdefault(row["id"], (source.parent, row))
    observations = defaultdict(list)
    reference_groups = defaultdict(list)
    for row in graph["observations"]:
        observations[row["source_id"]].append(row)
    for case in reference:
        reference_groups[case["source_id"]].append(case)
    evaluated = []
    for source_id in sorted(set(observations) | set(reference_groups)):
        directory, source = prepared[source_id]
        pages = checked_pages(directory, source)
        page_text = dict(pages)
        pinned = history.reports.get(source_id)
        if pinned and any(pinned[key] != source[key] for key in (
            "pdf_sha256", "text_sha256", "available_at", "published_at", "symbol", "version_status",
        )):
            raise ValueError(f"published source metadata mismatch: {source_id}")
        for row in observations[source_id]:
            if row["quote"] not in page_text.get(row["page"], ""):
                raise ValueError(f"observation evidence not verbatim: {source_id}:p{row['page']}")
        cases = reference_groups[source_id]
        if not cases:
            continue
        issuer = history.companies[source["symbol"]]
        predicted = {(cat, pg) for cat, pg, _quote, _rule in candidates(pages, issuer["name"], issuer["symbol"])}
        for case in cases:
            if (case["symbol"] != issuer["symbol"] or case["published_at"] != source["published_at"] or
                    compact(case["anchor"]) not in compact(page_text[case["page"]])):
                raise ValueError(f"reference evidence mismatch: {case['id']}")
            actual = (case["category_id"], case["page"]) in predicted
            evaluated.append({**case, "extracted": actual, "matches": actual == case["expected"]})
    tp = sum(row["expected"] and row["extracted"] for row in evaluated)
    fp = sum(not row["expected"] and row["extracted"] for row in evaluated)
    fn = sum(row["expected"] and not row["extracted"] for row in evaluated)
    tn = len(evaluated) - tp - fp - fn
    return {
        "exact_citations_verified": len(graph["observations"]),
        "reference_size": len(evaluated), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "cases": sorted(evaluated, key=lambda row: row["id"]),
    }


def main():
    directory = ROOT / "data" / "final_graph"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / ".fingraph" / "corpus")
    parser.add_argument("--graph", type=Path, default=directory / "graph.json")
    parser.add_argument("--reference", type=Path, default=directory / "audit_reference.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.graph, args.corpus, args.reference)
    body = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(body, encoding="utf-8", newline="\n")
    else:
        print(body, end="")


if __name__ == "__main__":
    main()
