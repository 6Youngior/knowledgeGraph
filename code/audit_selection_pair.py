"""Paired top-eight selection diagnostic on the first release. No fitting or trading."""
import argparse
import hashlib
import json
import math
import random
import statistics

from audit_signal_stress import ARCHIVE, EXPOSURE, K, PERIOD, prepare, require, weights

REPORT = "selection_pair.json"
BLOCK, DRAWS, SEED = 10, 4000, 4176


def compare(graph, price, endpoints, k=K):
    """Choose before observing returns. Evaluate both baskets at both five-day clocks."""
    require(graph.keys() == price.keys(), "different candidate sets")
    g, p = (weights(scores, "split", k) for scores in (graph, price))
    symbols = sorted(set(g) | set(p))
    delta = {s: (g.get(s, 0) - p.get(s, 0)) / EXPOSURE for s in symbols}
    require(abs(sum(delta.values())) < 1e-10, "unequal exposure")
    require(len(endpoints) == 4 and all(
        s in prices and math.isfinite(prices[s]) and prices[s] > 0
        for prices in endpoints for s in symbols), "missing or invalid selected quote")
    t, t1, t5, t6 = endpoints

    def gap(start, end):
        return 100 * math.fsum(delta[s] * (end[s] / start[s] - 1) for s in symbols)

    return {"replaced_slots": k * sum(max(x, 0) for x in delta.values()),
            "target_pp": gap(t, t5), "next_close_pp": gap(t1, t6)}


def summarize(values):
    """Moving-block percentile interval; resample paired differences, not securities."""
    n = len(values)
    require(n >= BLOCK, "too few days")
    rng = random.Random(SEED)
    samples = []
    for _ in range(DRAWS):
        starts = [rng.randrange(n - BLOCK + 1) for _ in range(math.ceil(n / BLOCK))]
        sample = [v for start in starts for v in values[start:start + BLOCK]][:n]
        samples.append(statistics.fmean(sample))
    cuts = statistics.quantiles(samples, n=40, method="inclusive")
    return {"mean_pp": round(statistics.fmean(values), 6),
            "block_95_pp": [round(cuts[i], 6) for i in (0, -1)],
            "positive": sum(v > 1e-10 for v in values),
            "negative": sum(v < -1e-10 for v in values)}


def build(folder=ARCHIVE):
    raw = {name: (folder / name).read_bytes().replace(b"\r\n", b"\n")
           for name in ("forecast.json", "history.json")}
    forecast, history = (json.loads(raw[name]) for name in ("forecast.json", "history.json"))
    days, marks, scores, _ = prepare(forecast, history)
    # The last t+6 close is outside the original simulator, but in the frozen history.
    calendar = history["calendar"]
    start = calendar.index(days[0])
    dates = calendar[start:start + len(scores) + PERIOD + 1]
    require(len(dates) == len(scores) + PERIOD + 1 and dates[:-1] == days, "incomplete span")
    last = dates[-1]
    marks[last] = {}
    for symbol, series in history["series"].items():
        for day, value in series:
            if day == last:
                require(symbol not in marks[last], "duplicate last quote")
                marks[last][symbol] = value

    rows = []
    for i, d in enumerate(sorted(scores)):
        predictions = forecast["dates"][d]["predictions"]
        # Both fields are percent forecasts at the same published precision.
        graph = {r["symbol"]: r["forecast_pct"][-1] for r in predictions}
        require(all(abs(graph[s] - 100 * v) <= 0.00000501
                    for s, v in scores[d]["with_graph"].items()), "wrong graph horizon")
        endpoints = [dates[i + j] for j in (0, 1, PERIOD, PERIOD + 1)]
        pair = compare(graph, scores[d]["price_volume"], [marks[x] for x in endpoints])
        rows.append({"dates": endpoints, **pair})
    target = [r["target_pp"] for r in rows]
    delayed = [r["next_close_pp"] for r in rows]
    return {"schema": "selection-pair-v1", "kind": "retrospective_gross_not_a_backtest",
            "build_id": forecast["build_id"],
            "inputs_sha256_lf": {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()},
            "top_k": K, "tie": "split", "block": BLOCK, "draws": DRAWS, "seed": SEED,
            "days": len(rows), "predictions": sum(len(m["with_graph"]) for m in scores.values()),
            "changed_days": sum(r["replaced_slots"] > 1e-10 for r in rows),
            "mean_replaced_slots": round(statistics.fmean(r["replaced_slots"] for r in rows), 6),
            "target": summarize(target), "next_close": summarize(delayed),
            "shift": summarize([b - a for a, b in zip(target, delayed)]),
            "rows": [{"dates": r["dates"], **{k: round(v, 9) for k, v in r.items() if k != "dates"}}
                     for r in rows]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    report = build()
    path = ARCHIVE / REPORT
    if parser.parse_args().write:
        path.write_text(json.dumps(report, allow_nan=False, separators=(",", ":")) + "\n",
                        encoding="utf-8", newline="\n")
    else:
        require(json.loads(path.read_bytes()) == report, "selection pair report drift")
    print({k: v for k, v in report.items() if k != "rows"})
