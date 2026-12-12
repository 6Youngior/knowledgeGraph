"""No-fit replay of the first released FinGragh signals; no model, internet or broker."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parents[1] / "data" / "final_forecast"
REPORT = "signal_stress.json"
METHODS = ("with_graph", "price_volume", "equal_weight")
PERIOD = 5
K = 8
CASH = 1_000_000
EXPOSURE = 0.95
MIN_COST = 5


def require(condition, message):
    if not condition:
        raise ValueError(message)


def weights(scores, mode, k=K):
    """Resolve a tied cut-off without any price or outcome from after the signal."""
    require(mode in ("code", "split"), "unknown tie policy")
    require(len(scores) >= k > 0 and all(math.isfinite(s) for s in scores.values()), "invalid scores")
    order = sorted(scores, key=lambda s: (-scores[s], s))
    boundary = scores[order[k - 1]]
    higher = [s for s in order if scores[s] > boundary]
    tied = [s for s in order if scores[s] == boundary]
    remain = k - len(higher)
    if mode == "code":
        tied = tied[:remain]
    return {**{s: EXPOSURE / k for s in higher},
            **{s: EXPOSURE / k * remain / len(tied) for s in tied}}


def rebalance(cash, units, prices, target, rate):
    """Trade net changes only. Missing execution/mark prices abort rather than disappear."""
    require(0 <= rate < 1 and all(0 <= w <= 1 for w in target.values())
            and sum(target.values()) <= EXPOSURE + 1e-10, "bad targets or fee")
    traded = sorted(set(units) | set(target))
    require(all(s in prices and math.isfinite(prices[s]) and prices[s] > 0 for s in traded), "missing quote")
    value = cash + sum(units[s] * prices[s] for s in sorted(units))
    amount = fees = 0.0
    orders = 0
    for s in traded:
        amount_s = abs(value * target.get(s, 0) - units.get(s, 0) * prices[s])
        if amount_s < 1e-7:
            continue
        amount += amount_s
        orders += 1
        fees += max(MIN_COST, amount_s * rate)
    updated = {s: value * w / prices[s] for s, w in target.items()}
    remaining = value * (1 - sum(target.values())) - fees
    require(remaining >= 0, "insufficient cash; do not borrow")
    return remaining, updated, amount, fees, orders


def simulate(days, marks, signals, rate, *, keep=False):
    """days[0] is the first signal. Trade on the next close; exit at days[-1]."""
    require(len(days) >= 3 and set(signals) <= set(days[:-2]), "bad time span")
    cash, units = CASH, {}
    turnover = cost = 0.0
    count = 0
    curve, decisions = [], []
    for prev, day in zip(days, days[1:]):
        prices = marks[day]
        if prev in signals or day == days[-1]:
            target = signals.get(prev, {})
            cash, units, notional, fee, orders = rebalance(cash, units, prices, target, rate)
            turnover += notional
            cost += fee
            count += orders
            if keep:
                decisions.append({"signal": prev if target else None, "execution": day,
                                  "symbols": sorted(target), "orders": orders,
                                  "turnover_cny": round(notional, 2), "fee_cny": round(fee, 2)})
        require(all(s in prices and math.isfinite(prices[s]) and prices[s] > 0 for s in units),
                f"missing mark on {day}")
        curve.append(cash + sum(units[s] * prices[s] for s in sorted(units)))
    require(not units, "exit not completed")
    peak = CASH
    drawdown = 0.0
    for value in curve:
        peak = max(peak, value)
        drawdown = min(drawdown, value / peak - 1)
    result = {"net_return_pct": round(100 * (cash / CASH - 1), 6),
              "max_drawdown_pct": round(drawdown * 100, 6),
              "turnover_to_initial": round(turnover / CASH, 6), "cost_cny": round(cost, 2),
              "orders": count, "final_cash_cny": round(cash, 2)}
    if keep:
        result["nav"] = [round(x / CASH, 8) for x in curve]
        result["trades"] = decisions
    return result


def prepare(forecast, history):
    require(forecast["build_id"] == history["build_id"] == "4e1ae3e1aced5743daaf", "wrong snapshot")
    require(history["adjustment"] == "current_qfq" and forecast["horizon"] == PERIOD,
            "unexpected adjustment or horizon")
    evaluation = forecast["evaluation"]
    start, stop = evaluation["segments"]["test"]
    end = evaluation["backtest"]["end"]
    calendar = history["calendar"]
    require(sorted(set(calendar)) == calendar, "bad calendar")
    days = [d for d in calendar if start <= d <= end]
    signal_days = [d for d in days if d <= stop]
    require((days[0], days[-1], signal_days[-1]) == (start, end, stop), "calendar truncation")
    marks = {d: {} for d in days}
    for s, points in history["series"].items():
        for day, price in points:
            if day in marks:
                require(s not in marks[day] and math.isfinite(price) and price > 0, "bad quote")
                marks[day][s] = price
    scores = {}
    ties = {m: [] for m in METHODS[:2]}
    for day in signal_days:
        rows = forecast["dates"][day]["predictions"]
        require(len(rows) == len(marks[day]) and {r["symbol"] for r in rows} == set(marks[day]),
                f"mismatched universe: {day}")
        scores[day] = {
            "with_graph": {r["symbol"]: r["score"] for r in rows},
            "price_volume": {r["symbol"]: r["price_volume_forecast_pct"][-1] for r in rows},
            "equal_weight": {r["symbol"]: 0.0 for r in rows},
        }
        for m in ties:
            ordered = sorted(scores[day][m].values(), reverse=True)
            if ordered[K - 1] == ordered[K]:
                ties[m].append(day)
        order = sorted(scores[day]["with_graph"], key=lambda s: (-scores[day]["with_graph"][s], s))
        require(order == [r["symbol"] for r in sorted(rows, key=lambda r: r["rank"])], "rank drift")
    return days, marks, scores, ties


def replay(days, marks, scores, offset, tie, fee_bps, *, keep=False):
    selected_days = sorted(scores)[offset::PERIOD]
    plans = {}
    for m in METHODS:
        signals = {day: weights(scores[day][m], tie, len(scores[day][m]) if m == "equal_weight" else K)
                   for day in selected_days}
        plans[m] = simulate(days, marks, signals, fee_bps / 10_000, keep=keep)
    return {"offset": offset, "tie": tie, "fee_bps": fee_bps, "decisions": len(selected_days),
            "first_signal": selected_days[0], "last_signal": selected_days[-1], "results": plans,
            "graph_minus_price_pp": round(plans["with_graph"]["net_return_pct"]
                                          - plans["price_volume"]["net_return_pct"], 6)}


def summarize(rows):
    returns = [r["results"]["with_graph"]["net_return_pct"] for r in rows]
    delta = [r["graph_minus_price_pp"] for r in rows]
    return {"fee_bps": rows[0]["fee_bps"], "tie": rows[0]["tie"],
            "positive": sum(x > 0 for x in returns), "ahead_of_price": sum(x > 0 for x in delta),
            "graph_min_pct": min(returns), "graph_median_pct": statistics.median(returns),
            "graph_max_pct": max(returns), "median_paired_delta_pp": statistics.median(delta)}


def build(folder=ARCHIVE):
    data = {name: (folder / name).read_bytes().replace(b"\r\n", b"\n")
            for name in ("forecast.json", "history.json")}
    forecast = json.loads(data["forecast.json"])
    history = json.loads(data["history.json"])
    days, marks, scores, ties = prepare(forecast, history)
    rows, groups = [], []
    for tie in ("code", "split"):
        for bps in (10, 20, 30):
            group = [replay(days, marks, scores, offset, tie, bps, keep=(tie, bps, offset) == ("code", 10, 0))
                     for offset in range(PERIOD)]
            rows.extend(group)
            groups.append(summarize(group))
    # Repeat with the same number of complete, non-overlapping five-session holding periods.
    periods = (len(days) - 1 - (PERIOD - 1) - 1) // PERIOD
    complete = []
    for offset in range(PERIOD):
        end = offset + periods * PERIOD + 1
        # All offsets must start from day zero, not offset twice.
        subset = {d: scores[d] for d in days[:end - PERIOD]}
        complete.append(replay(days[:end + 1], marks, subset, offset, "code", 10))
        require(complete[-1]["decisions"] == periods, "unequal holding periods")
        complete[-1]["exit"] = days[end]
    return {
        "schema": "fingragh-stress-v1", "kind": "retrospective_no_refit",
        "inputs_sha256_lf": {k: hashlib.sha256(v).hexdigest() for k, v in data.items()},
        "build_id": forecast["build_id"], "first_signal": days[0], "last_signal": max(scores),
        "exit": days[-1], "signal_days": len(scores), "nav_dates": days[1:],
        "universe_size": len(history["series"]), "forecast_rows": sum(len(m["with_graph"]) for m in scores.values()),
        "cutoff_ties": {k: len(v) for k, v in ties.items()},
        "terms": {"account_cny": CASH, "target_fraction": EXPOSURE, "top_k": K, "interval": PERIOD,
                  "execution": "next_close", "terminal": "liquidate", "min_order_cost_cny": MIN_COST,
                  "units": "fractional_current_qfq", "fees_bps_per_side": [10, 20, 30]},
        "groups": groups, "scenarios": rows, "complete_periods": complete,
        "limitations": ["基于首次图谱存档的历史压力测试，非新样本、非 Qlib 原组合。",
                        "事后固定股票池、当前前复权、允许零股，未模拟涨跌停、成交深度和冲击。",
                        "各换仓起点高度重叠，不能当作独立样本。"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate instead of checking")
    args = parser.parse_args()
    report = build()
    target = ARCHIVE / REPORT
    if args.write:
        target.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
                          encoding="utf-8", newline="\n")
    else:
        require(report == json.loads(target.read_bytes()), "stress report does not match source data")
    print(report["cutoff_ties"])
    for group in report["groups"]:
        print(group)
    print("Complete five-session periods:", summarize(report["complete_periods"]))


if __name__ == "__main__":
    main()
