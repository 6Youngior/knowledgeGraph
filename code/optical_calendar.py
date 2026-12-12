"""Offline matched-weekday diagnostic. No outcomes without --reveal."""
import argparse
from datetime import date, timedelta
import json
from statistics import median

import optical_event_graph as graph
from optical_event_quant import HISTORY, HOLD, measure, select

WEEKS = (2, 4, 6, 8, 10)


def _evaluate(event, history, reveal):
    day = event["event_date"]
    cal = history["calendar"]
    index = cal.index(day)
    if not index:
        raise ValueError("no prior session")
    companies = graph.classify(cal[index - 1])
    if reveal:
        report = measure(event, companies, history)
        replay = report["replay"]
        result = {k: replay[k] for k in ("status", "entry_date", "exit_date", "net_gap_pp")}
        selection = report["selection"]
    else:
        selection = select(event, companies, history)
        result = {"status": "planned" if selection["pairs"] else "unmatched"}
    result.update(selection=selection, roles={c["symbol"]: c["role"] for c in companies})
    return result


def study(event, registry, history, *, reveal=False):
    """Keep all five scheduled dates. Exclusions use the calendar, not prices."""
    day = event["event_date"]
    cal = history["calendar"]
    if cal != sorted(set(cal)) or day not in cal or cal[-1] > history["market_as_of"]:
        raise ValueError("invalid archived calendar or event date")
    before = cal[:cal.index(day)]
    blocked = set()
    for other in registry:
        anchor = other["event_date"]
        if anchor < day:
            start = before.index(anchor)
            blocked.update(before[start:start + HOLD + 2])
    controls = []
    for lag in WEEKS:
        d = (date.fromisoformat(day) - timedelta(weeks=lag)).isoformat()
        row = {"weeks_before": lag, "date": d}
        controls.append(row)
        if d not in before:
            row["status"] = "not_in_calendar"
            continue
        start = before.index(d)
        window = before[start:start + HOLD + 2]  # anchor, entry, five intervals
        if len(window) != HOLD + 2:
            row["status"] = "crosses_event"
        elif blocked.intersection(window):
            row["status"] = "registered_overlap"
        else:
            pseudo = dict(event_id=f"calendar-{d}", event_date=d, published_at=d)
            row.update(_evaluate(pseudo, history, reveal))
    actual = _evaluate(event, history, reveal)
    report = dict(event_date=day, actual=actual, controls=controls)
    if reveal:
        gaps = [c["net_gap_pp"] for c in controls if c["status"] == "complete"]
        real = actual["net_gap_pp"]
        # Holidays can make two calendar-spaced holding windows intersect.
        overlaps = [[a["date"], b["date"]] for i, a in enumerate(controls)
                    for b in controls[i+1:] if a["status"] == b["status"] == "complete"
                    and b["exit_date"] >= a["entry_date"]]
        report["summary"] = dict(
            overlapping_holds=overlaps,
            completed=len(gaps), scheduled=len(controls),
            median_pp=median(gaps) if gaps else None,
            abs_at_least_actual=sum(abs(g) >= abs(real) for g in gaps)
            if real is not None and gaps else None)
    return report


def audit(*, reveal=False):
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    registry = graph.events()
    return [study(event, registry, history, reveal=reveal) for event in registry]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reveal", action="store_true")
    parser.add_argument("--table", action="store_true")
    args = parser.parse_args()
    results = audit(reveal=args.reveal)
    if not args.table:
        print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        print("公告日 | 实际 | " + " | ".join(f"前{w}周" for w in WEEKS)
              + (" | 中位数 | 绝对差≥实际/完整" if args.reveal else ""))
        for result in results:
            cells = [result["event_date"]]
            for row in [result["actual"], *result["controls"]]:
                cells.append(f'{row["net_gap_pp"]:+.2f}' if row["status"] == "complete"
                             else row["status"])
            if args.reveal:
                s = result["summary"]
                n = s["abs_at_least_actual"]
                cells += [f'{s["median_pp"]:+.2f}' if s["completed"] else "—",
                          f'{n}/{s["completed"]}' if n is not None else "—"]
            print(" | ".join(cells))
            counts = [str(r["selection"]["counts"]["matched"]) if "selection" in r else "—"
                      for r in [result["actual"], *result["controls"]]]
            print("匹配家数   | " + " | ".join(counts))
            if args.reveal and s["overlapping_holds"]:
                print("持有窗重叠（锚点）:", s["overlapping_holds"])
