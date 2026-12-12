"""Re-score a frozen BM25+LLM run and add independently queried, dated graph rows."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date
from pathlib import Path

from final_graph import GraphHistory

DATA = Path(__file__).resolve().parents[1] / "data"
REPORT = "final_benchmark/rag_pair_audit.json"
INPUTS = {
    "workflow": "final_benchmark/workflow_results.json",
    "tasks": "final_benchmark/tasks.json",
    "graph": "final_graph/graph.json",
    "market": "final_forecast/history.json",
    "catalog": "corpus/documents.jsonl",
    "financial": "final_benchmark/peer_financial_results.json",
}


def require(check, msg):
    if not check:
        raise ValueError(msg)


def replay_rows(rag, graph, returns):
    """Keep every RAG choice, including possible false positives. Never use gold fields."""
    by_symbol = {row["symbol"]: row for row in rag}
    require(len(by_symbol) == len(rag), "duplicate RAG selection")
    for symbol, citation in graph.items():
        if symbol not in by_symbol:
            by_symbol[symbol] = {"symbol": symbol, **citation, "change_pct": returns[symbol]}
    return sorted(by_symbol.values(), key=lambda r: (-returns[r["symbol"]], r["symbol"]))


def check_source(row, catalog, cutoff):
    source = catalog[row["source_id"]]
    age = (date.fromisoformat(cutoff) - date.fromisoformat(source["available_at"])).days
    return (source["symbol"] == row["symbol"] and 0 <= age <= 550
            and source["published_at"] <= cutoff and source["version_status"] == "original_filing"
            and 1 <= row["page"] <= source["pages"] and bool(row["quote"].strip())
            and row["evidence"]["url"] == source["url"] + "#page=" + str(row["page"])
            and row["evidence"]["available_at"] == source["available_at"])


def grade(rows, expected, returns, verified):
    """Gold enters only here, after choosing the companies and ordering them."""
    selected = [r["symbol"] for r in rows]
    correct = [r["symbol"] for r in rows if r["symbol"] in expected and key(r) in verified
               and math.isclose(r["change_pct"], returns[r["symbol"]], abs_tol=0.010000001)]
    return {"complete": selected == expected and correct == expected, "verified_correct": len(correct),
            "missing": sorted(set(expected) - set(selected)), "extra": sorted(set(selected) - set(expected))}


def key(row):
    return tuple(row[k] for k in ("symbol", "source_id", "page", "quote"))


def task_pair(task, case, graph, catalog, history):
    as_of = task["as_of"]
    candidates = [item["symbol"] for item in task["candidates"]]
    index = history["calendar"].index(as_of)
    require(index >= 5, "no five-day history")
    start = history["calendar"][index - 5]
    require(as_of == case["as_of"] and [start, as_of] == case["price_dates"], "dates mismatch")
    prices = {s: dict(history["series"][s]) for s in candidates}
    returns = {s: (p[as_of] / p[start] - 1) * 100 for s, p in prices.items()}
    # Only original graph, before the point fixes prompted by these same questions.
    evidence = graph.business_evidence(as_of, task["category_id"], candidates)
    graph_rows = replay_rows([], evidence, returns)
    rag = case["results"]["rag"]["rows"]
    require({key(r) for r in graph_rows} == {key(r) for r in case["results"]["graph"]["rows"]},
            "original graph no longer reproduces the archived citations")
    require(rag == replay_rows(rag, {}, returns), "RAG would benefit from a separate sorting repair")
    merged = replay_rows(rag, evidence, returns)
    verified = set()
    for method in ("graph", "rag"):
        result = case["results"][method]
        require(result["reported_dates"] == [start, as_of], "endpoints differ: no free repair")
        for row in result["rows"]:
            require(row["symbol"] in candidates, "outside candidate pool")
            require(check_source(row, catalog, as_of), f"invalid citation in {task['id']}")
            if row["citation_verified"]:
                verified.add(key(row))  # Full PDF text is not in the public snapshot.
    expected = sorted((item["symbol"] for item in task["candidates"] if item["expected"]),
                      key=lambda s: (-returns[s], s))
    results = {name: grade(rows, expected, returns, verified) for name, rows in
               (("rag", rag), ("graph", graph_rows), ("union", merged))}
    for name in ("rag", "graph"):
        require(results[name]["complete"] == case["results"][name]["complete"], "grade drift")
    additions = [{"symbol": r["symbol"], "page": r["page"], "url": r["url"], "quote": r["quote"],
                  "available_at": r["available_at"], "change_pct": round(r["change_pct"], 4)}
                 for r in merged if r["symbol"] not in {x["symbol"] for x in rag}]
    return {"id": task["id"], "business": case["business"], "as_of": as_of, "start": start,
            "expected_count": len(expected), "results": results, "graph_additions": additions}


def pages(financial):
    cases = financial["cases"]
    both = [c for c in cases if c["graph"]["complete"] and c["bm25"]["complete"]]
    totals = {name: {"complete": sum(c[name]["complete"] for c in cases),
                     "pages_all": sum(c[name]["pages_examined"] for c in cases),
                     "pages_both_correct": sum(c[name]["pages_examined"] for c in both)}
              for name in ("graph", "bm25")}
    require({k: v["pages_both_correct"] for k, v in totals.items()} == financial["quality_matched"]["pages"],
            "matched page audit failed")
    return {"kind": "separate_rule_based_financial_retrieval", "tasks": len(cases),
            "both_correct_ids": [c["id"] for c in both], **totals}


def build(data=DATA):
    raw = {k: (data / path).read_bytes().replace(b"\r\n", b"\n") for k, path in INPUTS.items()}
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}
    run = json.loads(raw["workflow"])
    for name in ("graph", "tasks", "market"):
        require(hashes[name] == run[name + "_sha256"], f"wrong frozen input: {name}")
    graph = GraphHistory(json.loads(raw["graph"]))
    history = json.loads(raw["market"])
    catalog = {r["id"]: r for r in map(json.loads, raw["catalog"].splitlines())}
    tasks = json.loads(raw["tasks"])["cases"]
    require(len(tasks) == len(run["cases"]) == len({t["id"] for t in tasks}), "unmatched tasks")
    pairs = [task_pair(t, run["cases"][t["id"]], graph, catalog, history) for t in tasks]
    summary = {name: {field: sum(p["results"][name][field] for p in pairs)
                      for field in ("complete", "verified_correct")} for name in ("rag", "graph", "union")}
    for name in ("rag", "graph"):
        require(summary[name]["verified_correct"] == run["summary"][name]["verified_correct_selections"],
                "citation totals disagree with archive")
    runs = [r for r in run["runs"] if r["mode"] == "rag"]
    require(all(r["status"] == "completed" for r in runs)
            and sorted(r["as_of"] for r in runs) == sorted({t["as_of"] for t in tasks}), "batch mismatch")
    return {
        "schema": "fingragh-rag-pair-v1", "kind": "retrospective_frozen_answer_union",
        "inputs_sha256_lf": {INPUTS[k]: v for k, v in hashes.items()},
        "model": run["model"], "tasks": len(pairs), "expected_count": sum(p["expected_count"] for p in pairs),
        "summary": summary, "rag_archived_usage": {k: sum(r["usage"][k] for r in runs)
                                                for k in ("input_tokens", "output_tokens")},
        "cases": pairs, "separate_financial_task": pages(json.loads(raw["financial"])),
        "limitations": ["复用已公开答卷，事后并集回放，非新增模型运行或独立测试。",
                        "原文匹配沿用归档核验，复查披露日、原件目录、页码范围与行情。",
                        "并集可能引入误选，索引构建及维护成本未计。未证明降低模型开销。"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate the audit; default checks it")
    args = parser.parse_args()
    report = build()
    target = DATA / REPORT
    if args.write:
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8", newline="\n")
    else:
        require(report == json.loads(target.read_bytes()), "published RAG audit no longer matches")
    print(report["summary"], report["separate_financial_task"])


if __name__ == "__main__":
    main()
