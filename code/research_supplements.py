"""Small, dated projections of optional audit archives, never a backtest rerun."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _checked(folder: Path, filename: str, schema: str, inputs: tuple[str, ...]) -> dict | None:
    path = folder / filename
    if not path.is_file():
        return None
    doc = json.loads(path.read_bytes())
    if doc["schema"] != schema or set(doc["inputs_sha256_lf"]) != set(inputs):
        raise ValueError("核验文件版本不匹配")
    # Read hard-coded relative names only, not arbitrary paths supplied by a manifest.
    for name in inputs:
        digest = hashlib.sha256((folder / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if digest != doc["inputs_sha256_lf"][name]:
            raise ValueError("核验文件对应了其他版本的数据")
    return doc


def supplement(data_dir, cutoff, name):
    # These are retrospective course audits. Do not let the agent use them as a price signal.
    if cutoff < "2026-11-12":
        return None
    if name == "backtest":
        doc = _checked(data_dir / "final_forecast", "signal_stress.json", "fingragh-stress-v1",
                       ("forecast.json", "history.json"))
        if not doc or doc["exit"] > cutoff:
            return None
        groups = []
        for group in doc["groups"]:
            rows = [s for s in doc["scenarios"] if s["fee_bps"] == group["fee_bps"] and s["tie"] == group["tie"]]
            if sorted(r["offset"] for r in rows) != list(range(doc["terms"]["interval"])):
                raise ValueError("换仓起点记录不完整")
            groups.append({**group, "offset_count": len(rows)})
        return {"kind": doc["kind"], "archive": "signal_stress.json", "first_signal": doc["first_signal"],
                "exit": doc["exit"], "groups": groups, "terms": doc["terms"], "limitations": doc["limitations"],
                "tie_rule": "code 按证券代码处理并列，split 在并列股间均分权重。正收益和胜量价分别计数。"}
    if name == "benchmark":
        doc = _checked(data_dir, "final_benchmark/rag_pair_audit.json", "fingragh-rag-pair-v1", (
            "final_benchmark/workflow_results.json", "final_benchmark/tasks.json", "final_graph/graph.json",
            "final_forecast/history.json", "corpus/documents.jsonl", "final_benchmark/peer_financial_results.json"))
        if not doc or max(row["as_of"] for row in doc["cases"]) > cutoff:
            return None
        if len(doc["cases"]) != doc["tasks"] or len({r["id"] for r in doc["cases"]}) != doc["tasks"]:
            raise ValueError("核验题目数量不一致")
        return {"kind": doc["kind"], "archive": "rag_pair_audit.json", "tasks": doc["tasks"],
                "expected_count": doc["expected_count"], "summary": doc["summary"], "limitations": doc["limitations"],
                "note": "union 是固定 RAG 答卷加首版图谱补漏，非同业财务题，不等同本次模型的新答案。"}
    return None
