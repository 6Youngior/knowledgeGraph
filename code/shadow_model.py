"""A deterministic close-only shadow model. Never reads any saved forecast or outcomes."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from audit_signal_stress import require
from final_graph import GraphHistory
from forward_receipt import digest

DATA = Path(__file__).resolve().parents[1] / "data"
FOLDER = DATA / "shadow_trial"
BASE = "2026-11-12"
TRIAL = "2026-11-13"
END = "2026-12-11"
TRAIN = ("2021-05-07", "2024-12-23")
LABEL_CUTOFF = "2024-12-31"
RIDGE = 0.01
FEATURES = ("change_1", "change_5", "change_20", "volatility_20", "peer_5", "peer_20", "peer_count")
COLS = {"price_only": 4, "with_graph": 7}
GRAPH_HASH = "26a0bfacc9daae15ab08263fa9fe13021b54914ef3581854c8056b4fc3e5fba6"
HISTORY_HASH = "f7c8955ed45666c6b82f35df03b9b0388fb59a97d31c2f0bfb4e46e94ac3df72"


def read_archive(data=DATA):
    def load(file, expected):
        payload = (data / file).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(payload).hexdigest() == expected, f"unexpected archive: {file}")
        return json.loads(payload)
    graph = GraphHistory(load("final_graph/graph.json", GRAPH_HASH))
    history = load("final_forecast/history.json", HISTORY_HASH)
    require(history["calendar"][-1] == BASE and set(history["series"]) == set(graph.companies),
            "mismatched universe")
    return graph, history


def features(prices, graph, days, i):
    """Only use the 21 sessions ending on days[i]. No future filtering of peers."""
    require(20 <= i < len(days), "insufficient history")
    membership = graph.categories_at(days[i])
    changes = {}
    for symbol in sorted(prices):
        p = [prices[symbol].get(d) for d in days[i - 20:i + 1]]
        if any(v is None for v in p):
            continue
        require(all(math.isfinite(x) and x > 0 for x in p), "invalid price")
        daily = [y / x - 1 for x, y in zip(p, p[1:])]
        avg = math.fsum(daily) / len(daily)
        vol = math.sqrt(math.fsum((r - avg) ** 2 for r in daily) / len(daily))
        changes[symbol] = (daily[-1], p[-1] / p[-6] - 1, p[-1] / p[0] - 1, vol)
    result = {}
    for s, value in changes.items():
        peers = [other for other in changes if other != s
                 and membership.get(s, set()) & membership.get(other, set())]
        means = [math.fsum(changes[other][j] for other in peers) / len(peers)
                 if peers else 0.0 for j in (1, 2)]
        result[s] = (value + (*means, len(peers)), peers)
    return result


def training_rows(history, graph):
    # Cut before constructing either features or targets.
    days = [d for d in history["calendar"] if d <= LABEL_CUTOFF]
    prices = {s: {d: p for d, p in rows if d <= LABEL_CUTOFF} for s, rows in history["series"].items()}
    for i, day in enumerate(days):
        if not TRAIN[0] <= day <= TRAIN[1]:
            continue
        require(i + 5 < len(days), "label horizon crosses the training boundary")
        for symbol, (x, _) in features(prices, graph, days, i).items():
            quotes = prices[symbol]
            if all(d in quotes for d in days[i + 1:i + 6]):
                yield day, symbol, x, tuple(quotes[d] / quotes[day] - 1 for d in days[i + 1:i + 6])


def solve(matrix, rhs):
    """Partial pivoting for a small regularised system with five right hand sides."""
    n = len(matrix)
    a = [list(row) + list(target) for row, target in zip(matrix, rhs)]
    for j in range(n):
        pivot = max(range(j, n), key=lambda k: abs(a[k][j]))
        a[j], a[pivot] = a[pivot], a[j]
        require(abs(a[j][j]) > 1e-14, "singular design")
        a[j] = [v / a[j][j] for v in a[j]]
        for i in range(n):
            if i != j:
                a[i] = [x - a[i][j] * y for x, y in zip(a[i], a[j])]
    return [row[n:] for row in a]


def fit_model(history, graph):
    samples = list(training_rows(history, graph))
    n = len(samples)
    require(n > 0, "no usable training data")
    inputs, targets = zip(*[(x, y) for _, _, x, y in samples])
    mu = [math.fsum(c) / n for c in zip(*inputs)]
    scale = [math.sqrt(math.fsum((v - m) ** 2 for v in col) / n) or 1
             for m, col in zip(mu, zip(*inputs))]
    ym = [math.fsum(c) / n for c in zip(*targets)]
    z = [[(v - mu[i]) / scale[i] for i, v in enumerate(x)] for x in inputs]
    cols = list(zip(*z))
    cov = [[math.fsum(u * v for u, v in zip(a, b)) / n + (RIDGE if i == j else 0)
            for j, b in enumerate(cols)] for i, a in enumerate(cols)]
    rhs = [[math.fsum(u * (v - m) for u, v in zip(a, b)) / n
            for b, m in zip(zip(*targets), ym)] for a in cols]
    models = {key: solve([row[:k] for row in cov[:k]], rhs[:k]) for key, k in COLS.items()}
    # Freeze coefficients before inference to make JSON portable.
    def rounded(row):
        return [round(v, 12) for v in row]
    return {"schema": "fingragh-close-ridge-v1", "train": list(TRAIN), "last_label_allowed": LABEL_CUTOFF,
            "n": n, "days": len({d for d, *_ in samples}), "lambda": RIDGE, "features": list(FEATURES),
            "mean": rounded(mu), "sd": rounded(scale), "intercept": rounded(ym),
            "coefficients": {k: [rounded(row) for row in rows] for k, rows in models.items()},
            "graph_sha256": GRAPH_HASH, "history_sha256": HISTORY_HASH}


def infer(model, values, mode):
    coeff = model["coefficients"][mode]
    z = [(x - mu) / scale for x, mu, scale in zip(values, model["mean"], model["sd"])]
    require(len(z) == len(FEATURES) and len(coeff) == COLS[mode], "feature schema mismatch")
    return [round(intercept + math.fsum(x * w for x, w in zip(z, b)), 9)
            for intercept, b in zip(model["intercept"], zip(*coeff))]


def predict(model, history, graph, days, i):
    prices = {s: {d: p for d, p in rows if d <= days[i]} for s, rows in history["series"].items()}
    frame = features(prices, graph, days, i)
    rows = []
    for symbol, (values, peers) in frame.items():
        scores = {k: infer(model, values, k) for k in COLS}
        rows.append({"symbol": symbol, "name": graph.companies[symbol]["name"], "peers": peers,
                     "forecast_fraction": scores})
    return {"as_of": days[i], "model_digest": digest(model),
            "missing": sorted(set(graph.companies) - set(frame)), "rows": rows}
