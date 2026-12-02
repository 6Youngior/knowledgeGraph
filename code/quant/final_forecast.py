"""Verified market inputs and portable FinGragh forecast/replay artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.data import load_series, qlib_symbol

ROOT = Path(__file__).resolve().parents[2]
HORIZON = 5
TRAIN_END = "2024-12-31"
VALID_END = "2025-12-31"
DAY_ONE = "signal_close_to_future_close"


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temp.replace(path)


def market_close(source):
    """Return current QFQ closes indexed by market sessions and FinGragh symbols."""
    source = Path(source)
    manifest_bytes = (source / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    entries = {(entry["symbol"], entry["adjustment"]): entry for entry in manifest["series"]}
    if len(entries) != len(manifest["series"]):
        raise ValueError("行情清单含重复证券与复权方式")
    benchmark = load_series(source, entries[("sh000300", "none")])
    names, closes = {}, {}
    for (symbol, adjustment), entry in sorted(entries.items()):
        if adjustment != "qfq":
            continue
        raw = load_series(source, entries[(symbol, "none")])
        adjusted = load_series(source, entry)
        if not raw.index.equals(adjusted.index) or not adjusted.index.isin(benchmark.index).all():
            raise ValueError(f"{symbol} 日期与行情清单不一致")
        closes[symbol] = adjusted.close.where(raw.volume > 0)
        names[symbol] = entry["company"]
    return pd.DataFrame(closes, index=benchmark.index), names, hashlib.sha256(manifest_bytes).hexdigest()


def replay_window(close, date, predictions, horizon=HORIZON):
    position = close.index.get_loc(date)
    forward = close.iloc[position + 1:position + horizon + 1]
    future_dates = [day.date().isoformat() for day in forward.index]
    # Days with incomplete future market data remain pending. Missing security
    # quotes within a settled market window are represented individually.
    if len(forward) != horizon:
        return None
    outcomes = []
    for row in predictions:
        symbol = row["symbol"]
        base = close.at[date, symbol]
        path = (forward[symbol] / base - 1.0) * 100.0
        outcomes.append({"symbol": symbol, "actual_pct": [
            round(float(value), 5) if np.isfinite(value) else None for value in path
        ]})
    return {"future_dates": future_dates, "anchor": DAY_ONE, "outcomes": outcomes}


def publish(output, close, model, dates, evaluation, manifest_hash, extra=None):
    by_date, settled = {}, {}
    for date, predictions in sorted(dates.items()):
        key = date.date().isoformat()
        ordered = sorted(predictions, key=lambda row: (-row["score"], row["symbol"]))
        for rank, row in enumerate(ordered, 1):
            row["rank"] = rank
        outcome = replay_window(close, date, ordered)
        by_date[key] = {"predictions": ordered, "settled": outcome is not None}
        if outcome is not None:
            settled[key] = outcome
    # A shared digest lets consumers detect mixed generations after an update.
    build_id = hashlib.sha256(json.dumps(
        [manifest_hash, model, by_date, evaluation], ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()[:20]
    shared = {"build_id": build_id, "market_as_of": close.index[-1].date().isoformat(), "horizon": HORIZON}
    forecast = {
        **shared, "schema_version": "fingraph-forecast-v1", "model": model,
        "source_manifest_sha256": manifest_hash, "anchor": DAY_ONE, "latest_date": next(reversed(by_date)),
        "dates": by_date, "evaluation": evaluation, **(extra or {}),
    }
    history = {
        symbol: [[date.date().isoformat(), round(float(value), 6)] for date, value in prices.dropna().items()]
        for symbol, prices in close.items()
    }
    output = Path(output)
    write_json(output / "history.json", {
        **shared, "schema_version": "fingraph-forecast-v1",
        "adjustment": "current_qfq", "calendar": [day.date().isoformat() for day in close.index],
        "series": history,
    })
    write_json(output / "outcomes.json", {**shared, "schema_version": "fingraph-forecast-outcomes-v1", "dates": settled})
    write_json(output / "forecast.json", forecast)
    return forecast


def from_baseline(source, baseline_dir, output):
    """Compatibility export for the existing real Qlib five-day rankings."""
    close, names, manifest_hash = market_close(source)
    baseline_dir = Path(baseline_dir)
    baseline = json.loads((baseline_dir / "baseline.json").read_text(encoding="utf-8"))
    if manifest_hash != baseline["capture"]["source_manifest_sha256"]:
        raise ValueError("旧排序与指定行情快照不一致")
    positions = {qlib_symbol(symbol): symbol for symbol in close}
    dates = {}
    rows = pd.read_csv(baseline_dir / "test_predictions.csv", parse_dates=["datetime"])
    for row in rows.itertuples(index=False):
        symbol = positions[row.instrument]
        if np.isfinite(row.score) and pd.notna(close.at[row.datetime, symbol]):
            dates.setdefault(row.datetime, []).append({
                "symbol": symbol, "name": names[symbol], "score": round(float(row.score), 9),
            })
    feature_day = pd.Timestamp(baseline["feature_as_of"])
    dates[feature_day] = [
        {"symbol": row["symbol"], "name": row["name"], "score": round(float(row["score"]), 9)}
        for row in baseline["latest_ranking"]
    ]
    return publish(
        output, close, "Qlib Alpha158 / LightGBM", dates,
        {"status": "existing_ranking_baseline", "test_rank_ic_mean": baseline["rank_ic_mean"],
         "test_predictions": baseline["test_predictions"],
         "realized_trade_return_basis": "next_close_to_fifth_close_after_entry"},
        manifest_hash, {"score_type": "relative_ranking", "has_forecast_curve": False},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / ".fingraph/market/ai-a-share")
    parser.add_argument("--output", type=Path, default=ROOT / "data/final_forecast")
    parser.add_argument("--baseline-dir", type=Path, default=ROOT / "data/quant")
    parser.add_argument("--train", action="store_true", help="训练五个预测期限并执行真实历史回测")
    parser.add_argument("--work", type=Path, default=ROOT / ".fingraph/final/forecast")
    parser.add_argument("--graph", type=Path, help="已核验的历史业务关系 JSON")
    args = parser.parse_args()
    if args.graph is not None and not args.train:
        parser.error("--graph requires --train")
    if args.train:
        from quant.final_model import run

        result = run(args.source, args.output, args.work, args.graph)
    else:
        result = from_baseline(args.source, args.baseline_dir, args.output)
    print(json.dumps({key: result[key] for key in ("build_id", "market_as_of", "latest_date", "model")}, ensure_ascii=False))
