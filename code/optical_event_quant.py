"""Descriptive optical-chain event audit. select() never computes an outcome.

Inputs: optical_event_graph.optical_event(...)[event, companies], and the
frozen data/final_forecast/history.json. Dates are Shanghai calendar dates.
Only measure() reveals the subsequent five-close holding period.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
from statistics import fmean

HISTORY = Path(__file__).resolve().parents[1] / "data/final_forecast/history.json"
PEERS = ("assembly", "component", "chip")
LOOKBACK, HOLD, SIDE_BPS = 20, 5, 10
SHANGHAI = timezone(timedelta(hours=8))

LIMITATIONS = [
    "按事件前一交易日已有披露分组。角色表示产业链位置，不代表事件订单、营收暴露或未受影响。",
    "光模块逐家匹配其他光链环节中前20个交易日涨幅最近者，可重复使用；同距按代码排序。无成交额，不匹配流动性。",
    "固定样本、当前前复权收盘价，非历史时点快照。事件和样本可能有选择偏差；不作因果、显著性或可交易性推断。",
    "公告日后首个交易日收盘至再过5个交易日收盘，不计入此前反应。双边各10基点为示例，不验证停牌、涨跌停或实际成交。",
]


def _day(value):
    if len(value) == 10:
        return date.fromisoformat(value).isoformat()
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timestamp needs timezone")
    return stamp.astimezone(SHANGHAI).date().isoformat()


def _closes(history, symbol, dates):
    # Never advance a missing mark to the next quote or substitute zero.
    wanted = set(dates)
    marks = {}
    for day, close in history["series"].get(symbol, []):
        if day not in wanted:
            continue
        if day in marks:
            raise ValueError("duplicate quote")
        if (type(close) not in (float, int) or not math.isfinite(close) or close <= 0):
            return None
        marks[day] = close
    if len(marks) == len(wanted):
        return marks[dates[-1]] / marks[dates[0]] - 1
    return None


def select(event, companies, history):
    """Freeze labels and matches without requiring the post-event calendar."""
    day = _day(event["event_date"])
    if _day(event["published_at"]) != day:
        raise ValueError("publication and event date disagree")
    calendar = history["calendar"]
    if calendar != sorted(set(calendar)):
        raise ValueError("invalid trading calendar")
    stop = bisect_left(calendar, day)
    prior = calendar[stop - 1] if stop else None
    window = calendar[stop - LOOKBACK - 1:stop] if stop > LOOKBACK else []
    counts = Counter(dict.fromkeys(("module", *PEERS, "research", "unknown",
                                    "missing_module", "missing_peer"), 0))
    modules, peers, seen = {}, {}, set()
    for company in companies:
        symbol = company["symbol"]
        if symbol in seen:
            raise ValueError("duplicate company")
        seen.add(symbol)
        role = company["role"]
        evidence = company.get("evidence") or []
        if role not in ("module", *PEERS, "research", "unknown"):
            raise ValueError("unsupported optical role")
        if not prior or not evidence or not all(
            e.get("available_at") and _day(e["available_at"]) <= prior for e in evidence
        ):
            role = "unknown"
        counts[role] += 1
        if role in ("research", "unknown"):
            continue
        momentum = _closes(history, symbol, window) if window else None
        if momentum is None:
            counts["missing_module" if role == "module" else "missing_peer"] += 1
        elif role == "module":
            modules[symbol] = momentum
        else:
            peers[symbol] = momentum

    pairs = []
    if peers:
        for symbol, value in sorted(modules.items()):
            peer = min(peers, key=lambda p: (abs(peers[p] - value), p))
            pairs.append({"symbol": symbol, "peer": peer, "momentum_pct": 100 * value,
                          "peer_momentum_pct": 100 * peers[peer]})
    counts.update(total=len(seen), eligible_modules=len(modules), eligible_peers=len(peers),
                  matched=len(pairs), distinct_peers=len({p["peer"] for p in pairs}))
    return {"event_id": event["event_id"], "event_date": day, "prior_session": prior,
            "lookback_start": window[0] if window else None, "counts": dict(counts),
            "pairs": pairs, "limitations": list(LIMITATIONS)}


def measure(event, companies, history):
    """Reveal outcomes, keeping matches fixed even if a selected quote is missing."""
    selection = select(event, companies, history)
    replay = {"status": "unmatched", "entry_date": None, "exit_date": None, "pairs": [],
              "valid_pairs": 0, "missing_pairs": 0, "side_bps": SIDE_BPS,
              "module_pct": None, "peer_pct": None, "gap_pp": None,
              "module_net_pct": None, "peer_net_pct": None, "net_gap_pp": None}
    report = {"selection": selection, "replay": replay}
    if not selection["pairs"]:
        return report
    calendar = history["calendar"]
    start = bisect_right(calendar, selection["event_date"])
    window = calendar[start:start + HOLD + 1]
    if len(window) != HOLD + 1:
        replay["status"] = "insufficient_window"
        return report

    replay.update(entry_date=window[0], exit_date=window[-1])
    for pair in selection["pairs"]:
        a, b = (_closes(history, pair[k], window) for k in ("symbol", "peer"))
        complete = a is not None and b is not None
        replay["pairs"].append({**pair, "module_pct": None if a is None else 100 * a,
                                "peer_pct": None if b is None else 100 * b,
                                "gap_pp": 100 * (a - b) if complete else None})
        replay["valid_pairs" if complete else "missing_pairs"] += 1
    if replay["missing_pairs"]:
        replay["status"] = "missing_quotes"
        return report

    # Two equal-weight long baskets, not a long-short trading simulation.
    cost = SIDE_BPS / 10000
    for key in ("module", "peer"):
        gross = fmean(p[key + "_pct"] for p in replay["pairs"])
        replay[key + "_pct"] = gross
        replay[key + "_net_pct"] = (100 + gross) * (1 - cost) / (1 + cost) - 100
    replay.update(status="complete", gap_pp=replay["module_pct"] - replay["peer_pct"],
                  net_gap_pp=replay["module_net_pct"] - replay["peer_net_pct"])
    return report


if __name__ == "__main__":
    import optical_event_graph as graph

    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    reports = []
    for record in graph.events():
        packet = graph.optical_event(record["event_id"], record["event_date"])
        reports.append(measure(packet["event"], packet["companies"], history))
    print(json.dumps(reports, ensure_ascii=False, indent=2, allow_nan=False))
