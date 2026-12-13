"""Retrospective diagnostics for live_quant. Not a Pi/MCP tool: reads future labels.

Run from repository root: python code/audit_live_quant.py
No tuning, download, provider credentials or saved predictions.
"""
from __future__ import annotations

from collections import Counter
import json
from statistics import mean

from audit_signal_stress import require
from final_graph import GraphHistory
from forward_receipt import digest
import live_quant as quant
import shadow_model as sm
from shadow_trial import metrics


def fit_proof(model, graph, history):
    """Delete all later observations and labels *before* rebuilding the frozen fit."""
    cutoff = model["last_label_allowed"]
    original = json.loads((sm.DATA / "final_graph/graph.json").read_bytes())
    reports = {key: rec for key, rec in graph.reports.items() if rec["available_at"] <= cutoff}
    train_graph = GraphHistory({**original, "reports": list(reports.values()),
                                "observations": [r for r in original["observations"] if r["source_id"] in reports]})
    days = [d for d in history["calendar"] if d <= cutoff]
    train_data = {"calendar": days, "series": {
        s: [[d, p] for d, p in rows if d <= cutoff] for s, rows in history["series"].items()}}
    refit = sm.fit_model(train_data, train_graph)
    require(refit == model and digest(refit) == quant.COEFFICIENTS, "training prefix does not reproduce frozen model")
    counts = Counter()
    last = ""
    for signal, _, x, _ in sm.training_rows(train_data, train_graph):
        counts[x[-1]] += 1
        last = max(signal, last)
    require((min(counts), max(counts)) == (0, quant.TRAIN_PEER_MAX), "unexpected training peer range")
    return {"model_sha256": digest(refit), "rows": refit["n"], "dates": refit["days"], "reports": len(reports),
            "last_signal": last, "last_label": days[days.index(last) + quant.HORIZON], "peer_counts": dict(counts),
            "extra_peer_pp_other_inputs_fixed": round(100 * refit["coefficients"]["with_graph"][-1][-1]
                                                       / refit["sd"][-1], 6)}


def quote_proof(market, history):
    """Compare the original and expanded snapshots without splicing either into the other."""
    overlap = [d for d in history["calendar"] if d >= market.days[0]]
    require(overlap == market.days[:len(overlap)], "calendar mismatch")
    common = unequal = 0
    gaps = []
    for s, bars in history["series"].items():
        a, b = dict(bars), market.prices[s]
        shared = set(a) & set(b)
        common += len(shared)
        unequal += sum(a[d] != b[d] for d in shared)
        gaps.extend(100 * abs(a[v] / a[u] - b[v] / b[u]) for u, v in zip(overlap, overlap[5:])
                    if u in shared and v in shared)
    return {"calendar_days": len(market.days), "by_adjustment": dict(Counter(market.adjustments.values())),
            "missing_closes": sum(len(set(market.days) - set(p)) for p in market.prices.values()),
            "common_dates": len(overlap), "common_closes": common, "different_closes": unequal,
            "common_five_day_pairs": len(gaps), "max_difference_pp": round(max(gaps), 6),
            "above_0.1pp": sum(x > .1 for x in gaps)}


def score(rows):
    """Each comparable (signal date, stock) gets one vote. Ties never count as hits."""
    actual = [y for _, _, y in rows]
    result = {"n": len(rows), "actual_mean_pct": round(mean(actual), 4),
              "actual_up": sum(y > 0 for y in actual), "actual_flat": sum(y == 0 for y in actual),
              "unchanged_mae_pp": round(mean(map(abs, actual)), 4)}
    for name, field in (("graph", "with_graph_5d_pct"), ("price", "price_only_5d_pct")):
        values = [r[field] for _, r, _ in rows]
        result[name] = {"mae_pp": round(mean(abs(x - y) for x, y in zip(values, actual)), 4),
                        "mean_pct": round(mean(values), 4), "up": sum(x > 0 for x in values),
                        "hits": sum(x*y > 0 for x, y in zip(values, actual))}
        by_day = {}
        for (day, _, y), x in zip(rows, values):
            by_day.setdefault(day, []).append((x, y))
        valid = [metrics(*zip(*pairs))["rank_ic"] for pairs in by_day.values() if len(pairs) > 1]
        ranks = [v for v in valid if v is not None]
        result[name].update(ranking_days=len(ranks), mean_spearman=round(mean(ranks), 4) if ranks else None)
    return result


def matched_panel(market, original_symbols):
    """All available non-overlapping 5-session targets after a single 21-close warm-up."""
    days = market.days
    coverage = Counter()
    forecasts = []
    for i in range(20, len(days) - 5, 5):
        signal = quant._signal(market, i)
        coverage["signal_dates"] += 1
        for symbol in sorted(market.graph.companies):
            row, _ = quant._predict(market.model, signal, symbol, "")
            if row is not None:
                forecasts.append((i, row))
            elif symbol not in signal[0]:
                coverage["missing_input"] += 1
            elif not signal[1].get(symbol):
                coverage["no_current_business"] += 1
            else:
                coverage["no_eligible_peer"] += 1
    # Settle only after locking every forecast. Missing exits are not silently filled.
    coverage["forecasts"] = len(forecasts)
    paired = []
    for i, row in forecasts:
        p = market.prices[row["symbol"]]
        if days[i+5] not in p:
            coverage["missing_exit"] += 1
            continue
        paired.append((days[i], row, 100 * (p[days[i+5]] / p[days[i]] - 1)))
    coverage["above_training_range_scored"] = sum(r["peer_count_extrapolated"] for _, r, _ in paired)
    return {"first": days[20], "last": days[forecasts[-1][0]], "coverage": dict(coverage),
            "all": score(paired),
            "original": score([p for p in paired if p[1]["symbol"] in original_symbols]),
            "added": score([p for p in paired if p[1]["symbol"] not in original_symbols])}


def peer_change():
    """A sensitivity check, with no label or correct/incorrect claim for the latest day."""
    output = []
    for peers in (["新易盛", "光迅科技"], ["新易盛"]):
        run = quant.live_forecast(sm.DATA, sm.END, sm.END, ["中际旭创"], peers, "transceiver")
        require(run["status"] == "ok", "cannot reproduce the peer contrast")
        row = run["predictions"][0]
        output.append({k: row[k] for k in ("peers", "with_graph_5d_pct", "price_only_5d_pct", "attribution_5d_pp")})
    return output


def costs():
    """Stress both existing demo cases, never use the results for model selection."""
    cases = {"chips": {"symbols": ["688256.SH", "688041.SH"]},
             "transceiver": {"business": "transceiver", "top_k": 2}}
    panel = {}
    for name, options in cases.items():
        sample = {}
        for rate in (0, 10, 20):
            run = quant.live_backtest(sm.DATA, sm.END, sm.END, **options, lookback=60, cost_bps=rate)
            require(run["status"] == "ok", f"{name}: missing simulation")
            if rate:
                require(windows == run["windows"], "changing fee modified a selection")
            else:
                windows = run["windows"]
            sample[rate] = {k: {field: r[field] for field in ("orders", "orders_needing_review",
                                                               "net_return_pct", "max_drawdown_pct")}
                            for k, r in run["results"].items()}
        panel[name] = sample
    return panel


def run():
    market = quant._market(sm.DATA, sm.END)
    original, history = sm.read_archive()
    return {"fit": fit_proof(market.model, original, history), "prices": quote_proof(market, history),
            "matched": matched_panel(market, original.companies), "peer_change": peer_change(), "costs_bps": costs()}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, allow_nan=False, indent=2))
