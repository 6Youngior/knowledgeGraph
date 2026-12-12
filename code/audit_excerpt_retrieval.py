"""Page retrieval on the same frozen excerpts, not full-document question answering."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

from final_benchmark import INTENT, TAXONOMY, WORD, compact, limits

DATA = Path(__file__).resolve().parents[1] / "data"
FILE = DATA / "final_benchmark/excerpt_retrieval.json"
BUDGETS = (1, 3, 5, 10)
METHODS = ("literal_bm25", "alias_bm25", "graph_first")


def terms(text):
    """Chinese unigrams and in-word bigrams, plus whole Latin / numeric tokens."""
    words = re.findall(r"[一-龥]+|[a-z0-9]+", compact(text).lower())
    for word in words:
        if word.isascii():
            yield word
        else:
            yield from word
            yield from (word[i:i + 2] for i in range(len(word) - 1))


def bm25(lengths, vectors, boosts):
    if not lengths:
        return []
    average = sum(lengths) / len(lengths)
    df = [sum(v[i] > 0 for v in vectors) for i in range(len(boosts))]
    weights = [w * math.log(1 + (len(lengths) - d + .5) / (d + .5)) for d, w in zip(df, boosts)]
    return [sum(w * f * 2.2 / (f + 1.2 * (.25 + .75 * size / average))
                for w, f in zip(weights, v)) for size, v in zip(lengths, vectors)]


def page_pool(rows, as_of, candidates):
    """Merge shared page excerpts; all methods have exactly the same text."""
    start, end = limits(as_of)
    pages = {}
    for r in rows:
        if r["symbol"] not in candidates or not start <= r["available_at"] <= end:
            continue
        key = (r["symbol"], r["source_id"], r["page"])
        entry = pages.setdefault(key, {"categories": set(), "quotes": set(), "date": r["available_at"]})
        entry["categories"].add(r["category_id"])
        entry["quotes"].add(r["quote"])
    return pages


def ranked_pages(rows, as_of, candidates, category, label):
    pool = page_pool(rows, as_of, candidates)
    keys = sorted(pool)
    text = [compact("。".join(sorted(pool[k]["quotes"]))) for k in keys]
    tokens = [Counter(terms(t)) for t in text]
    query = sorted(set(terms(label)))
    literal = bm25([max(1, sum(c.values())) for c in tokens],
                   [[c[t] for t in query] for c in tokens], [1] * len(query))
    phrase, table = TAXONOMY[category]
    frequencies = [[max(len(phrase.findall(t)), len(table.findall(t))), *(t.count(w) for w in INTENT)]
                   for t in text]
    alias = bm25([max(1, len(WORD.findall(t))) for t in text], frequencies, [2] + [1] * len(INTENT))
    # Stable order: exact category (hybrid only), lexical relevance, date, canonical page key.
    def rank(values, hybrid=False):
        order = sorted(range(len(keys)), key=lambda i: (
            hybrid and category in pool[keys[i]]["categories"], values[i], pool[keys[i]]["date"]),
            reverse=True)
        return [keys[i] for i in order]
    return {"literal_bm25": rank(literal), "alias_bm25": rank(alias), "graph_first": rank(alias, True)}


def evaluate(source, task, observations, labels):
    candidates = {r["symbol"] for r in task["candidates"]}
    category = task["category_id"]
    lists = ranked_pages(observations, task["as_of"], candidates, category, labels[category])
    # The only use of reference answers is below, after all rankings have been computed.
    gold = {(r["symbol"], "src:filing-" + r["report"], r["page"])
            for r in task["candidates"] if r["expected"]}
    available = gold.intersection(lists["literal_bm25"])
    # Directly inspectable page coordinates, including misses beyond the display budget.
    audit = [{"symbol": k[0], "source_id": k[1], "page": k[2],
              "rank": {method: sequence.index(k) + 1 for method, sequence in lists.items()}}
             for k in sorted(available)]
    return {"id": task["id"], "set": source, "as_of": task["as_of"], "business": labels[category],
            "candidates": len(candidates), "pool_pages": len(lists["alias_bm25"]),
            "gold_pages": len(gold), "available_gold_pages": len(available), "page_trace": audit,
            "ranks": {k: [i + 1 for i, page in enumerate(v) if page in gold] for k, v in lists.items()}}


def summary(cases):
    rows = {}
    for name in METHODS:
        rows[name] = [{"k": k, "pages_shown": sum(min(c["pool_pages"], k) for c in cases),
                       "hits": sum(sum(x <= k for x in c["ranks"][name]) for c in cases),
                       "all_found": sum(sum(x <= k for x in c["ranks"][name]) == c["gold_pages"]
                                        for c in cases)}
                      for k in BUDGETS]
    return {"tasks": len(cases), "candidate_decisions": sum(c["candidates"] for c in cases),
            "gold_pages": sum(c["gold_pages"] for c in cases),
            "available_gold_pages": sum(c["available_gold_pages"] for c in cases), "methods": rows}


def build(data=DATA):
    folder = data / "final_benchmark"
    paths = [data / "final_graph/graph.json", folder / "tasks.json", folder / "holdout_tasks.json"]
    payloads = [p.read_bytes().replace(b"\r\n", b"\n") for p in paths]
    graph, initial, later = map(json.loads, payloads)
    labels = {c["id"]: c["label"] for c in graph["categories"]}
    cases = [evaluate(name, t, graph["observations"], labels) for name, tasks in
             (("initial", initial), ("later", later)) for t in tasks["cases"]]
    return {"schema": "fingragh-excerpt-retrieval-v1", "kind": "retrospective_page_ranking",
            "sha256_lf": {p.name: hashlib.sha256(b).hexdigest() for p, b in zip(paths, payloads)},
            "observations": len(graph["observations"]), "overall": summary(cases),
            "by_set": {name: summary([c for c in cases if c["set"] == name]) for name in ("initial", "later")},
            "cases": cases, "limitations": ["仅比较初版图谱摘录的参考页排序，不比较全文答案。",
                                        "目标页由原题库指定；其他有效出处不加分。题库已公开，属于事后诊断。"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = build()
    if args.write:
        FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    elif report != json.loads(FILE.read_bytes()):
        raise ValueError("excerpt retrieval evidence changed")
    print(report["overall"])
    print(report["by_set"])


if __name__ == "__main__":
    main()
