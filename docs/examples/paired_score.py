"""Score a reviewer-completed blind sheet; keep errors and incomplete pairs in view."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


# These verification keys are never imported by the model runner or MCP server.
REQUIRED_PAGES = {
    "scope": {"1225185699:1", "1225185699:2"},
    "rewind": {"1225617676:1"},
    "fallback": {"1225678180:1", "1225678180:2"},
    "compare": {"1225678180:1", "1225714602:14"},
}
CHECKS = ("facts", "scope", "citations", "cutoff")


def totals(rows):
    """Counts of source page references, not counts of entire pages read."""
    return {
        "runs": len(rows),
        "source_pages": sum(len(set(row["pages"])) for row in rows),
        "calls": sum(len(row["calls"]) for row in rows),
        "seconds": round(sum(row["seconds"] for row in rows), 3),
        "tokens": (sum(row["usage"]["total"] for row in rows)
                   if rows and all(row["usage"] for row in rows) else None),
    }


def score(runs, marks):
    by_id = {r["id"]: r for r in marks}
    if (not runs or len({r["id"] for r in runs}) != len(runs) or len(by_id) != len(marks)
            or {r["id"] for r in runs} != set(by_id)):
        raise ValueError("答卷缺失、重复或编号无法对应。")
    grouped, questions = {}, {}
    for row in runs:
        mark = by_id[row["id"]]
        if any(mark[key] != row[key] for key in ("answer", "question", "as_of")):
            raise ValueError("评分表中的原题、日期或答卷已被修改。")
        if any(type(mark.get(key)) is not bool for key in CHECKS):
            raise ValueError("请逐份将四项标注为 true 或 false。")
        case, arm = row["case"], row["arm"]
        task = (row["question"], row["as_of"])
        if questions.setdefault(case, task) != task:
            raise ValueError("同一题的两组问题或研究日不一致。")
        pair = grouped.setdefault(case, {})
        if arm in pair or arm not in {"text", "graph"} or case not in REQUIRED_PAGES:
            raise ValueError("组别或题目不合法。")
        missing = REQUIRED_PAGES[case].difference(row["pages"])
        passed = row["status"] == "answered" and not missing and all(mark[k] for k in CHECKS)
        pair[arm] = {"passed": passed, "missing_pages": sorted(missing), "status": row["status"]}
    counts = {"both": 0, "graph_only": 0, "text_only": 0, "neither": 0}
    shared = set()
    for case, pair in grouped.items():
        if set(pair) != {"text", "graph"}:
            raise ValueError("存在未成对题目，不能只统计单组。")
        if pair["text"]["passed"] and pair["graph"]["passed"]:
            shared.add(case)
            counts["both"] += 1
        elif pair["text"]["passed"]:
            counts["text_only"] += 1
        elif pair["graph"]["passed"]:
            counts["graph_only"] += 1
        else:
            counts["neither"] += 1
    summary = {}
    for arm in ("text", "graph"):
        rows = [row for row in runs if row["arm"] == arm]
        summary[arm] = {"all": totals(rows), "both_passed": totals([r for r in rows if r["case"] in shared])}
    return {"counts": counts, "metrics": summary, "cases": grouped}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("marked", type=Path)
    options = parser.parse_args()
    try:
        trace = json.loads(options.trace.read_bytes())
        sheet = json.loads(options.marked.read_bytes())
        print(json.dumps(score(trace["runs"], sheet), indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"无法汇总评分：{error}") from None
