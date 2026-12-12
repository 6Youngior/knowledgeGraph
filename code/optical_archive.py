"""Web and Agent adapter: hypothesis data and later outcomes are separate reads."""
from datetime import date
import json
import re

import optical_event_graph as graph
import optical_event_quant as quant

CASE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")
ROLE_NAMES = {"module": "光模块整件", "assembly": "整件代工", "component": "光器件",
              "chip": "光芯片", "research": "研发线索", "unknown": "未核实"}
EVENT_FIELDS = ("event_id", "title", "event_date", "published_at", "source_url")


def catalog(data_dir, cutoff):
    """Only events already public by the selected Shanghai research date."""
    day = date.fromisoformat(cutoff)
    return [{key: row[key] for key in EVENT_FIELDS} for row in graph.events(data_dir=data_dir)
            if date.fromisoformat(row["event_date"]) <= day]


def detail(data_dir, event_id, cutoff):
    if not isinstance(event_id, str) or not CASE_ID.fullmatch(event_id):
        raise KeyError("无此归档事件")
    visible = catalog(data_dir, cutoff)
    active = next((item for item in visible if item["event_id"] == event_id), None)
    if active is None:
        raise KeyError("该研究日没有这条事件记录")
    result = graph.optical_event(event_id, cutoff, data_dir=data_dir)
    if result["prior_session"] >= active["event_date"] or any(
            date.fromisoformat(ev["available_at"]) > date.fromisoformat(result["prior_session"])
            for row in result["companies"] for ev in row["evidence"]):
        raise ValueError("原文披露晚于选样日")
    # Never forward fields from an arbitrary record into the Agent's tool output.
    companies = [{"symbol": row["symbol"], "company": row["company"], "role": row["role"],
                  "role_label": ROLE_NAMES[row["role"]],
                  "evidence": [{key: ev[key] for key in ("quote", "available_at", "source_url", "page", "title")
                                if key in ev} for ev in row["evidence"]]}
                 for row in result["companies"]]
    selection = quant.select(active, companies, _history(data_dir, result["prior_session"]))
    return {"event": active, "prior_session": result["prior_session"], "companies": companies,
            "coverage": result["coverage"], "limitations": result["limitations"], "selection": selection}


def _history(data_dir, cutoff):
    with (data_dir / "final_forecast" / "history.json").open(encoding="utf-8") as f:
        history = json.load(f)
    # Pass only eligible closes to either the matching rule or explicit outcome replay.
    return {"calendar": [d for d in history["calendar"] if d <= cutoff],
            "series": {s: [[d, p] for d, p in rows if d <= cutoff] for s, rows in history["series"].items()}}


def outcome(data_dir, event_id, cutoff):
    """Explicit reveal only. Recheck availability without accepting user-supplied cohort labels."""
    result = detail(data_dir, event_id, cutoff)
    solved = quant.measure(result["event"], result["companies"], _history(data_dir, cutoff))
    if solved["selection"] != result["selection"]:
        raise ValueError("事后数据改变了事前对照，已停止复盘")
    return solved
