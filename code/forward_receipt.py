"""Freeze a same-day paper trial or reproduce an explicitly historical demonstration.

No network, model calls, broker, or real orders. An external timestamp is required
to demonstrate when a digest was published. A local hash alone proves no such thing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from audit_signal_stress import ARCHIVE, CASH, EXPOSURE, K, METHODS, MIN_COST, require, simulate, weights

SHANGHAI = timezone(timedelta(hours=8))
DEMO_DAY = "2026-10-19"
REFERENCE_END = "2026-11-12"
FORMAT = "fingragh-paper-receipt-v1"
TERMS = {"capital_cny": CASH, "equity_fraction": EXPOSURE, "top_k": K, "tie": "split",
         "entry_session": 1, "exit_session": 5, "per_side_bps": 10, "min_order_cny": MIN_COST,
         "close": "current_qfq", "fractional_shares": True}
HISTORICAL = "historical_demo"
PENDING = "same_day_unverified_timestamp"


def canonical(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(payload):
    return hashlib.sha256(canonical(payload)).hexdigest()


def universe():
    original = json.loads((ARCHIVE.parent / "final_graph/graph.json").read_bytes())
    return sorted(r["symbol"] for r in original["companies"])


def lock(forecast, *, now, demo=False):
    today = now.astimezone(SHANGHAI)
    day = DEMO_DAY if demo else today.date().isoformat()
    require(forecast["schema_version"] == "fingraph-forecast-v1" and forecast["horizon"] == 5
            and forecast["anchor"] == "signal_close_to_future_close"
            and forecast["score_type"] == "predicted_five_day_return_fraction", "incompatible forecast")
    evaluation = forecast["evaluation"]
    train, valid = (evaluation["segments"][k] for k in ("train", "valid"))
    require(train[0] <= train[1] < valid[0] <= valid[1] < day, "training/validation overlaps trial")
    if not demo:
        require(day > REFERENCE_END and today.weekday() < 5 and today.hour >= 15,
                "seal only after the Shanghai close on the signal day")
        require(forecast["market_as_of"] == forecast["latest_date"] == max(forecast["dates"]) == day
                and not forecast["dates"][day]["settled"], "need a fresh, unsettled same-day forecast")
    predictions = forecast["dates"][day]["predictions"]
    require(sorted(r["symbol"] for r in predictions) == universe(), "need a complete same-pool snapshot")
    rows = []
    for p in sorted(predictions, key=lambda r: r["symbol"]):
        score = p["score"]
        base = p["price_volume_forecast_pct"]
        require(len(base) == len(p["forecast_pct"]) == 5
                and all(type(v) in (int, float) and math.isfinite(v) for v in (score, base[-1], p["forecast_pct"][-1]))
                and abs(p["forecast_pct"][-1] - 100 * score) < .00001, "invalid forecast values")
        rows.append({"symbol": p["symbol"], "with_graph": score, "price_volume": base[-1] / 100})
    return {"schema": FORMAT, "kind": HISTORICAL if demo else PENDING, "day": day,
            "created_local": None if demo else today.isoformat(timespec="seconds"),
            "forecast_sha256_canonical": digest(forecast), "build_id": forecast["build_id"],
            "model": forecast["model"], "training": evaluation["training"], "train": train, "valid": valid,
            "graph_sha256": evaluation["historical_graph"]["source_sha256"], "terms": dict(TERMS), "rows": rows}


def settle(receipt, expected, history, *, now):
    require(expected == digest(receipt), "receipt digest differs from prior commitment")
    require(receipt["schema"] == FORMAT and receipt["terms"] == TERMS, "unsupported receipt terms")
    day = receipt["day"]
    demo = receipt["kind"] == HISTORICAL
    today = now.astimezone(SHANGHAI)
    if demo:
        require(day == DEMO_DAY, "invalid demo")
    else:
        timestamp = datetime.fromisoformat(receipt["created_local"]).astimezone(SHANGHAI)
        require(receipt["kind"] == PENDING and day > REFERENCE_END
                and timestamp.date().isoformat() == day and timestamp.hour >= 15, "invalid signal time")
    require(history["adjustment"] == TERMS["close"] and history["schema_version"] == "fingraph-forecast-v1",
            "wrong history format or adjustment")
    calendar = history["calendar"]
    require(calendar == sorted(set(calendar)) and calendar[-1] == history["market_as_of"], "bad calendar")
    start = calendar.index(day)
    dates = calendar[start:start + 6]
    require(len(dates) == 6, "pending: missing fifth trading session")
    if not demo:
        require(calendar[-1] < today.date().isoformat() or
                (calendar[-1] == today.date().isoformat() and today.hour >= 15), "future closes")
    require(all(date.fromisoformat(d).weekday() < 5 for d in dates), "non-weekday in session calendar")
    symbols = universe()
    require(sorted(r["symbol"] for r in receipt["rows"]) == symbols, "incomplete locked universe")
    marks = {d: {} for d in dates}
    for s in symbols:
        for d, value in history["series"][s]:
            if d in marks:
                require(s not in marks[d] and math.isfinite(value) and value > 0, "invalid settlement price")
                marks[d][s] = value
    require(all(len(marks[d]) == len(symbols) for d in dates), "missing quotes; no silent drop")
    outputs = {}
    for method in METHODS:
        if method == "equal_weight":
            target = {s: EXPOSURE / len(symbols) for s in symbols}
        else:
            target = weights({r["symbol"]: r[method] for r in receipt["rows"]}, TERMS["tie"])
        result = simulate(dates, marks, {day: target}, TERMS["per_side_bps"] / 10000, keep=True)
        result["target"] = target
        outputs[method] = result
    return {"kind": receipt["kind"], "receipt_sha256": expected, "valuation_sha256": digest(marks),
            "signal": day, "dates": dates[1:], "entry": dates[1], "exit": dates[5],
            "return_intervals": 4, "results": outputs,
            "graph_minus_price_pp": round(outputs["with_graph"]["net_return_pct"]
                                          - outputs["price_volume"]["net_return_pct"], 6),
            "notice": "历史演示，不能作前瞻证据。" if demo else "须独立核对事前时间戳及行情来源；仅模拟，不是实盘。"}


def save_new(path, doc):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="read-only replay of 2026-10-19; not a forward claim")
    seal = sub.add_parser("seal", help="requires a newly published same-day snapshot")
    seal.add_argument("--forecast", required=True, type=Path)
    seal.add_argument("--out", required=True, type=Path)
    score = sub.add_parser("settle")
    score.add_argument("--receipt", required=True, type=Path)
    score.add_argument("--digest", required=True)
    score.add_argument("--history", required=True, type=Path)
    score.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    now = datetime.now(SHANGHAI)
    if args.cmd == "demo":
        card = lock(json.loads((ARCHIVE / "forecast.json").read_bytes()), now=now, demo=True)
        report = settle(card, digest(card), json.loads((ARCHIVE / "history.json").read_bytes()), now=now)
    elif args.cmd == "seal":
        card = lock(json.loads(args.forecast.read_bytes()), now=now)
        save_new(args.out, card)
        print("Publish receipt and canonical digest before the next open:", digest(card))
        return
    else:
        report = settle(json.loads(args.receipt.read_bytes()), args.digest,
                        json.loads(args.history.read_bytes()), now=now)
        save_new(args.out, report)
    print(report["kind"], report["entry"], "->", report["exit"])
    for method, row in report["results"].items():
        print(method, row["net_return_pct"], "%", "CNY", row["final_cash_cny"])


if __name__ == "__main__":
    main()
