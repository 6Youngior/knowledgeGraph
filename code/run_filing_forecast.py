"""Compare dated financial statements and business peers in two forecast windows."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from filing_financials import FILE, SCHEMA_VERSION
from quant.data import purged_segments
from quant.final_forecast import HORIZON, ROOT, write_json
from quant.final_model import (
    TEST_END, daily_rank_ic, day_mask, fit_predict, graph_panel, long_series, model_inputs, simulate, summarize_forecast,
)
from run_peer_controls import BLOCK_SESSIONS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, paired_interval


MAX_REPORT_AGE_DAYS = 365
RATIO_NAMES = ("FILING_REVENUE_GROWTH", "FILING_PARENT_MARGIN", "FILING_OPERATING_MARGIN",
               "FILING_CASH_MARGIN", "FILING_LIABILITIES_SHARE")
FEATURE_NAMES = (*RATIO_NAMES, "FILING_AGE_DAYS", "FILING_HALF_YEAR")


def report_ratios(values):
    def value(metric, field="amount_cny"):
        return float(values.get(metric, {}).get(field, np.nan))

    def ratio(numerator, denominator):
        return numerator / denominator if np.isfinite(numerator) and np.isfinite(denominator) and denominator > 0 else np.nan

    revenue = value("revenue")
    return (
        ratio(revenue, value("revenue", "comparator_cny")) - 1,
        ratio(value("parent_net_profit"), revenue),
        ratio(value("operating_profit"), revenue),
        ratio(value("operating_cash_flow"), revenue),
        ratio(value("total_liabilities"), value("total_assets")),
    )


def filing_features(payload, close):
    """Use the latest disclosed period, with no mixing of values across reports."""
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("无法使用该版本的合并报表数据")
    symbol_index = {symbol: i for i, symbol in enumerate(close.columns)}
    filings = []
    for report in payload["reports"]:
        if report["symbol"] not in symbol_index:
            continue
        end, available = (pd.Timestamp(report[key]) for key in ("period_end", "available_at"))
        if end >= available:
            raise ValueError(f"财报时点不一致：{report['source_id']}")
        ratios = report_ratios(report["values"])
        filings.append((available, end, report["source_id"], symbol_index[report["symbol"]], ratios,
                        int(report["period_type"] == "half_year")))
    filings.sort(key=lambda row: row[:4])
    latest, cursor = {}, 0
    matrix = np.full((*close.shape, len(FEATURE_NAMES)), np.nan, dtype="float32")
    for i, day in enumerate(close.index):
        while cursor < len(filings) and filings[cursor][0] <= day:
            row = filings[cursor]
            column = row[3]
            previous = latest.get(column)
            if previous is None or (row[1], row[0], row[2]) > (previous[1], previous[0], previous[2]):
                latest[column] = row
            cursor += 1
        for column, (_, end, _, _, ratios, half_year) in latest.items():
            age_days = (day - end).days
            if age_days <= MAX_REPORT_AGE_DAYS and np.isfinite(ratios).any():
                matrix[i, column] = (*ratios, age_days, half_year)
    return {name: pd.DataFrame(matrix[:, :, field], index=close.index, columns=close.columns)
            for field, name in enumerate(FEATURE_NAMES)}


def compare_window(name, close, panel, labels, graph, financials, segments, inference, through, work):
    with_graph, _, _, status = graph_panel(panel, close, graph, segments)
    if with_graph is None:
        raise ValueError(f"{name} 的验证期图谱覆盖不足")
    variants = {"price_volume": panel, "with_graph": with_graph,
                "with_financials": panel.join(financials), "with_both": with_graph.join(financials)}
    forecasts, metrics, daily = {}, {}, {}
    gains = long_series(labels[-1])
    for kind, data in variants.items():
        directory = work / name / kind
        directory.mkdir(parents=True, exist_ok=True)
        print(f"{name} 训练 {kind}", flush=True)
        forecast, iterations = fit_predict(data, labels, segments, inference, directory)
        metrics[kind] = {"boosting_iterations_by_day": iterations, **summarize_forecast(forecast, labels, segments)}
        forecasts[kind] = forecast
        score = forecast.loc[day_mask(forecast.index, *segments["test"])].iloc[:, -1]
        daily[kind] = daily_rank_ic(score, gains.reindex(score.index))

    trading = simulate(forecasts, close, segments, HORIZON, through=through)
    # A constant score has no rank correlation. Compare the same trading days
    # across all four arms, and retain each arm's usable-day count separately.
    common_days = pd.DataFrame(daily).dropna()
    coverage = {}
    for part, boundaries in segments.items():
        observed = financials.loc[day_mask(financials.index, *boundaries), list(RATIO_NAMES)].notna()
        coverage[part] = {"stock_days": len(observed), "with_any_ratio": int(observed.any(axis=1).sum()),
                          "by_ratio": {key: int(value) for key, value in observed.sum().items()}}
    return {
        "segments": {key: list(days) for key, days in segments.items()},
        "graph_validation_coverage": status["validation_days_with_at_least_five_peer_rows_share"],
        "financial_coverage": coverage,
        "metrics": metrics,
        "same_day_rank_ic": {"days": len(common_days), "means": {key: float(value) for key, value in common_days.mean().items()}},
        "paired_rank_ic": {
            "graph_over_price_volume": paired_interval(common_days["with_graph"], common_days["price_volume"]),
            "financials_over_price_volume": paired_interval(common_days["with_financials"], common_days["price_volume"]),
            "financials_over_graph": paired_interval(common_days["with_both"], common_days["with_graph"]),
            "graph_over_financials": paired_interval(common_days["with_both"], common_days["with_financials"]),
        },
        "trading": {key: value for key, value in trading.items() if key != "curve"},
    }


def compare(source, graph, filings, work, reference_path):
    work.mkdir(parents=True, exist_ok=True)
    receipt = json.loads(reference_path.read_bytes())
    close, _, market_hash, recent, panel, labels, recent_inference = model_inputs(source, work)
    graph_hash = hashlib.sha256(graph.read_bytes()).hexdigest()
    if (market_hash, graph_hash) != (receipt["market_manifest_sha256"], receipt["graph_sha256"]):
        raise ValueError("财报预测对照要求使用此前锁定的行情与业务图谱")
    filing_bytes = filings.read_bytes()
    rows = filing_features(json.loads(filing_bytes), close)
    financials = pd.DataFrame({key: long_series(value).reindex(panel.index) for key, value in rows.items()})
    older_year_end = "2025-12-31"
    earlier = purged_segments(close.index, {
        "train": (close.index[80].date().isoformat(), "2023-12-31"),
        "valid": ("2024-01-01", "2024-12-31"),
        "test": ("2025-01-01", older_year_end),
    }, HORIZON)
    windows = {"2025": (earlier, day_mask(panel.index, "2025-01-01", older_year_end), older_year_end),
               "2026": (recent, recent_inference, TEST_END)}
    results = {name: compare_window(name, close, panel, labels, graph, financials, *window, work)
               for name, window in windows.items()}
    actual = results["2026"]
    if actual["segments"] != receipt["segments"]:
        raise ValueError("2026 年评分分段与已发布的同行对照不一致")
    for kind in ("price_volume", "with_graph"):
        if (actual["metrics"][kind] != receipt["metrics"][kind] or
                actual["trading"]["summary"][kind] != receipt["trading"]["summary"][kind]):
            raise ValueError(f"2026 年 {kind} 基线无法复现")
    return {
        "market_manifest_sha256": market_hash, "graph_sha256": graph_hash,
        "financials_sha256": hashlib.sha256(filing_bytes).hexdigest(),
        "reference_sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        "filing_features": list(FEATURE_NAMES), "max_report_age_days": MAX_REPORT_AGE_DAYS,
        "bootstrap": {"block_sessions": BLOCK_SESSIONS, "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED},
        "windows": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / ".fingraph/market/ai-a-share")
    parser.add_argument("--graph", type=Path, default=ROOT / "data/final_graph/research_graph.json")
    parser.add_argument("--filings", type=Path, default=ROOT / "data" / FILE)
    parser.add_argument("--reference", type=Path, default=ROOT / "data/final_forecast/peer_controls.json")
    parser.add_argument("--work", type=Path, default=ROOT / ".fingraph/final/filing-forecast/models")
    parser.add_argument("--output", type=Path, default=ROOT / "data/final_forecast/filing_forecast_experiment.json")
    args = parser.parse_args()
    result = compare(args.source, args.graph, args.filings, args.work.resolve(), args.reference)
    write_json(args.output, result)
    print(args.output, flush=True)


if __name__ == "__main__":
    main()
