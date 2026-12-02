"""Compare business, broad industry, and shuffled peer features on the same market window."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from final_graph import GraphHistory
from quant.final_forecast import HORIZON, ROOT, write_json
from quant.final_model import (
    daily_rank_ic, day_mask, fit_predict, graph_panel, long_series, model_inputs, simulate, summarize_forecast,
)


SHUFFLE_SEEDS = (4101, 4102, 4103, 4104, 4105)
BLOCK_SESSIONS = 10
BOOTSTRAP_DRAWS = 4000
BOOTSTRAP_SEED = 4176


def shuffled_businesses(universe, seed):
    """Swap dated profiles among issuers with the same number of visible businesses."""
    shuffled = sorted(universe)
    random.Random(seed).shuffle(shuffled)
    order = {symbol: index for index, symbol in enumerate(shuffled)}

    def reassign(active):
        buckets = defaultdict(list)
        for symbol, businesses in active.items():
            buckets[len(businesses)].append(symbol)
        return {symbol: active[donor] for row in buckets.values()
                for symbol, donor in zip(sorted(row), sorted(row, key=order.__getitem__), strict=True)}

    return reassign


def paired_interval(rank_ic, reference):
    differences = rank_ic.subtract(reference).dropna().sort_index().to_numpy()
    if len(differences) < BLOCK_SESSIONS:
        raise ValueError("有效交易日太少，无法计算配对区块区间。")
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    starts = rng.integers(0, len(differences) - BLOCK_SESSIONS + 1,
                          size=(BOOTSTRAP_DRAWS, math.ceil(len(differences) / BLOCK_SESSIONS)))
    positions = (starts[:, :, None] + np.arange(BLOCK_SESSIONS)).reshape(BOOTSTRAP_DRAWS, -1)
    samples = differences[positions[:, :len(differences)]].mean(axis=1)
    lower, upper = np.quantile(samples, [0.025, 0.975])
    return {"paired_days": len(differences), "mean_difference": float(differences.mean()),
            "interval_95": [float(lower), float(upper)]}


def compare(source, graph_path, work, reference_path):
    work.mkdir(parents=True, exist_ok=True)
    reference = json.loads(reference_path.read_bytes())
    graph_sha256 = hashlib.sha256(graph_path.read_bytes()).hexdigest()
    market_sha256 = hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest()
    if graph_sha256 != reference["graph_sha256"] or market_sha256 != reference["market_manifest_sha256"]:
        raise ValueError("预测对照必须使用补录图谱实验的同一版图谱和行情。")
    close, _, manifest_hash, segments, panel, labels, inference = model_inputs(source, work)
    if manifest_hash != market_sha256 or {name: list(days) for name, days in segments.items()} != reference["segments"]:
        raise ValueError("行情或训练时段与已发布实验不一致。")
    graph = GraphHistory.from_file(graph_path)
    category_groups = {key: info["group"] for key, info in graph.categories.items()}

    def broad_industry(active):
        return {symbol: {category_groups[category] for category in businesses}
                for symbol, businesses in active.items()}

    treatments = {"price_volume": None, "with_graph": None, "broad_industry": broad_industry}
    treatments.update({f"shuffle_{seed}": shuffled_businesses(graph.companies, seed) for seed in SHUFFLE_SEEDS})
    forecasts, metrics, paired_series, coverage = {}, {}, {}, {}
    for name, transform in treatments.items():
        features = panel
        if name != "price_volume":
            features, _, _, graph_status = graph_panel(panel, close, graph_path, segments, transform=transform)
            coverage[name] = graph_status["validation_days_with_at_least_five_peer_rows_share"]
            if features is None:
                raise ValueError(f"{name} 的同行特征覆盖不足，无法完成配对对照。")
        model_dir = work / name
        model_dir.mkdir(exist_ok=True)
        print(f"训练 {name}", flush=True)
        predictions, iterations = fit_predict(features, labels, segments, inference, model_dir)
        forecasts[name] = predictions
        metrics[name] = {"boosting_iterations_by_day": iterations, **summarize_forecast(predictions, labels, segments)}
        if name in ("price_volume", "with_graph", "broad_industry"):
            score = predictions.loc[day_mask(predictions.index, *segments["test"])].iloc[:, -1]
            paired_series[name] = daily_rank_ic(score, long_series(labels[-1]).reindex(score.index))

    trading = simulate(forecasts, close, segments, HORIZON)
    for name in ("price_volume", "with_graph"):
        if metrics[name] != reference["metrics"][name] or trading["summary"][name] != reference["trading_summary"][name]:
            raise ValueError(f"{name} 与此前的补录图谱实验无法复现。")
    if [trading["start"], trading["end"]] != reference["trading_period"]:
        raise ValueError("成交日期与此前的补录图谱实验不一致。")
    return {
        "market_manifest_sha256": market_sha256,
        "graph_sha256": graph_sha256,
        "segments": segments,
        "shuffle_seeds": list(SHUFFLE_SEEDS),
        "bootstrap": {"block_sessions": BLOCK_SESSIONS, "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED},
        "metrics": metrics,
        "graph_validation_coverage": coverage,
        "paired_rank_ic": {name: paired_interval(paired_series["with_graph"], paired_series[name])
                           for name in ("price_volume", "broad_industry")},
        "trading": {key: value for key, value in trading.items() if key != "curve"},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / ".fingraph/market/ai-a-share")
    parser.add_argument("--graph", type=Path, default=ROOT / "data/final_graph/research_graph.json")
    parser.add_argument("--reference", type=Path, default=ROOT / "data/final_forecast/research_graph_experiment.json")
    parser.add_argument("--work", type=Path, default=ROOT / ".fingraph/final/peer-controls")
    parser.add_argument("--output", type=Path, default=ROOT / "data/final_forecast/peer_controls.json")
    args = parser.parse_args()
    result = compare(args.source, args.graph, args.work.resolve(), args.reference)
    write_json(args.output, result)
    print(args.output, flush=True)


if __name__ == "__main__":
    main()
