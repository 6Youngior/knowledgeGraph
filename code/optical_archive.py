"""Web and Agent adapter: hypothesis data and later outcomes are separate reads."""
from datetime import date
import json
import re

import optical_event_graph as graph
import optical_event_quant as quant
import optical_sensitivity as sensitivity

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
    history = _history(data_dir, cutoff)
    solved = quant.measure(result["event"], result["companies"], history)
    if solved["selection"] != result["selection"]:
        raise ValueError("事后数据改变了事前对照，已停止复盘")
    plan = sensitivity.design(result["event"], result["companies"],
                              _history(data_dir, result["prior_session"]))
    check = sensitivity.reveal(plan, history)
    summary = {"status": check["status"], "matched": plan["counts"]["matched"],
               "supported": len(plan["supported"])}
    if check["status"] == "complete":
        by_design = check["net_gap_pp"]
        single = [v for k, v in by_design.items() if k.startswith("only:")]
        if not single or (check["entry_date"], check["exit_date"]) != (
                solved["replay"]["entry_date"], solved["replay"]["exit_date"]):
            raise ValueError("稳健性核验与原回放不是同一窗口")
        if abs(by_design["nearest"] - solved["replay"]["net_gap_pp"]) > 1e-9:
            raise ValueError("稳健性核验不能复现原配对")
        summary.update(equal_gap_pp=by_design["equal"], single_gap_low_pp=min(single),
                       single_gap_high_pp=max(single), supported_gap_pp=by_design["supported_blend"])
    return {**solved, "sensitivity": summary}
