"""Train frozen five-horizon models and compare otherwise identical graph features."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from quant.data import prepare_market, purged_segments, qlib_symbol

TEST_END = "2026-11-12"
PEER_WINDOWS = (5, 20)
TOP_RANK = 5
PORTFOLIO_SIZE = 8
ROUNDS = 96
MIN_VALID_PEER_ROWS = 5


def forward_labels(close, horizon=5):
    """Forecast reference is today's close. Shifts follow the market calendar."""
    return [close.shift(-step).div(close).sub(1) for step in range(1, horizon + 1)]


def peer_features(close, membership, explanations=None):
    """A date's peers are direct evidenced business matches, excluding self."""
    trailing = {days: close.div(close.shift(days)).sub(1) for days in PEER_WINDOWS}
    counts = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    means = {days: close * np.nan for days in PEER_WINDOWS}
    for day in close.index:
        groups = membership(day.date().isoformat(), list(close.columns))
        by_business = {}
        for symbol, businesses in groups.items():
            if symbol in close.columns:
                for business in businesses:
                    by_business.setdefault(business, set()).add(symbol)
        for symbol in close.columns:
            peers = sorted(set().union(*(by_business[b] for b in groups.get(symbol, ()))) - {symbol})
            if not peers:
                continue
            for days in PEER_WINDOWS:
                available = trailing[days].loc[day, peers].dropna()
                if not available.empty:
                    means[days].at[day, symbol] = float(available.mean())
                if days == PEER_WINDOWS[-1]:
                    counts.at[day, symbol] = len(available)
                    if explanations is not None and not available.empty:
                        explanations[(day, qlib_symbol(symbol))] = list(available.index[:4])
    return {"GRAPH_PEERS": counts, **{f"GRAPH_PEER_RETURN_{days}": means[days] for days in PEER_WINDOWS}}


def long_series(frame):
    copy = frame.rename(columns=qlib_symbol).rename_axis(index="datetime", columns="instrument")
    return copy.stack(future_stack=True)


def day_mask(index, start, end):
    dates = index.get_level_values("datetime")
    return (dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))


def features(source, work, close):
    import qlib
    from qlib.contrib.data.loader import Alpha158DL
    from qlib.data import D

    capture, trading_days = prepare_market(source, work / "qlib_data")
    if not close.index.equals(trading_days):
        raise ValueError("预测行情与 Qlib 成交日历不一致")
    qlib.init(
        provider_uri=str(work / "qlib_data"), region="cn", kernels=1,
        expression_cache=None, dataset_cache=None, logging_level=logging.WARNING,
    )
    instruments = [row["qlib_symbol"] for row in capture["stocks"]]
    expressions, names = Alpha158DL.get_feature_config()
    panel = D.features(instruments, expressions, start_time=capture["data_start"], end_time=capture["data_end"])
    panel.columns = names
    panel = panel.swaplevel().sort_index()
    observed = long_series(close).reindex(panel.index).notna()
    return panel.loc[observed].astype("float32").replace([np.inf, -np.inf], np.nan)


def fit_predict(panel, labels, segments, inference, save_path):
    params = {
        "objective": "regression", "metric": "l2", "verbosity": -1,
        "learning_rate": 0.05, "num_leaves": 15, "min_data_in_leaf": 100,
        "seed": 1729, "deterministic": True, "force_col_wise": True, "num_threads": 4,
    }
    fit = day_mask(panel.index, *segments["train"])
    valid = day_mask(panel.index, *segments["valid"])
    result, iterations = [], []
    for day, label in enumerate(labels, 1):
        y = long_series(label).reindex(panel.index)
        train_rows, valid_rows = fit & y.notna(), valid & y.notna()
        train = lgb.Dataset(panel.loc[train_rows], label=y.loc[train_rows])
        validate = lgb.Dataset(panel.loc[valid_rows], label=y.loc[valid_rows], reference=train)
        model = lgb.train(
            params, train, num_boost_round=ROUNDS, valid_sets=[validate],
            callbacks=[lgb.early_stopping(12, verbose=False)],
        )
        prediction = pd.Series(model.predict(panel.loc[inference]), index=panel.loc[inference].index)
        if not np.isfinite(prediction).all():
            raise ValueError("收盘预测出现非有限值")
        model.save_model(str(save_path / f"day-{day}.txt"))
        result.append(prediction)
        iterations.append(model.best_iteration)
    return pd.concat(result, axis=1, keys=range(1, len(labels) + 1)), iterations


def daily_rank_ic(scores, returns):
    from qlib.contrib.eva.alpha import calc_ic

    return calc_ic(scores, returns, dropna=True)[1]


def summarize_forecast(predictions, labels, segments):
    test = predictions.loc[day_mask(predictions.index, *segments["test"])]
    closes = [long_series(label).reindex(test.index) for label in labels]
    score = test.iloc[:, -1]
    gain = closes[-1]
    rank_ic = daily_rank_ic(score, gain)
    positives, visits, total_move = 0, 0, 0.0
    for _, day in score.groupby(level="datetime", sort=True):
        # Rank first, then count observed outcomes, preserving missingness.
        # Index is sorted by instrument before the stable score sort.
        observed = gain.reindex(day.sort_values(ascending=False, kind="stable").head(TOP_RANK).index).dropna()
        positives += int((observed > 0).sum())
        visits += len(observed)
        total_move += float(observed.sum())
    quarter_rank = {}
    for quarter, values in rank_ic.groupby(rank_ic.index.to_period("Q"), sort=True):
        finite = values.dropna()
        quarter_rank[str(quarter)] = {
            "observed_trading_days": int(len(finite)),
            "rank_ic_mean": float(finite.mean()) if not finite.empty else None,
        }
    return {
        "ranking_test_days": int(rank_ic.notna().sum()),
        "rank_ic_mean": float(rank_ic.mean()) if rank_ic.notna().any() else None,
        "top_five_positive_share": positives / visits if visits else None,
        "top_five_observed_outcomes": visits,
        "top_five_mean_actual_move_pct": total_move * 100 / visits if visits else None,
        "all_stocks_positive_share": float((gain.dropna() > 0).mean()),
        "all_stocks_mean_actual_move_pct": float(gain.mean() * 100),
        "mae_pct_by_day": [float((test.iloc[:, i] - y).abs().mean() * 100) for i, y in enumerate(closes)],
        "flat_baseline_mae_pct_by_day": [float(y.abs().mean() * 100) for y in closes],
        "predictions_with_five_day_price": int(gain.notna().sum()),
        "rank_ic_by_quarter": quarter_rank,
    }


def simulate(predictions, close, segments, horizon, *, through=TEST_END):
    from qlib.contrib.evaluate import backtest_daily
    from qlib.contrib.strategy import TopkDropoutStrategy

    from quant.strategies import EqualWeightUniverse

    first_signal = next(iter(predictions.values())).iloc[:, -1]
    eligible = first_signal.loc[day_mask(first_signal.index, *segments["test"])]
    decisions = eligible.index.get_level_values("datetime").unique().sort_values()[::horizon]
    start = close.index[close.index.get_loc(decisions[0]) + 1]
    # Qlib also needs the next session beyond the final simulated close.
    end = close.index[(close.index <= pd.Timestamp(through))][-2]
    eligible = eligible.loc[eligible.index.get_level_values("datetime").isin(decisions)]
    settings = {
        "start_time": start.date().isoformat(), "end_time": end.date().isoformat(),
        "account": 1_000_000, "benchmark": "SH000300",
        "exchange_kwargs": {"deal_price": "close", "limit_threshold": None,
                            "open_cost": 0.001, "close_cost": 0.001, "min_cost": 5},
    }
    policies = {
        mode: TopkDropoutStrategy(signal=forecast.iloc[:, -1].reindex(eligible.index),
                                  topk=PORTFOLIO_SIZE, n_drop=PORTFOLIO_SIZE)
        for mode, forecast in predictions.items()
    }
    momentum = long_series(close.div(close.shift(20)).sub(1)).reindex(eligible.index).dropna()
    policies["momentum_20d"] = TopkDropoutStrategy(signal=momentum, topk=PORTFOLIO_SIZE, n_drop=PORTFOLIO_SIZE)
    policies["equal_weight"] = EqualWeightUniverse(signal=eligible)
    results, curves = {}, {}
    for name, policy in policies.items():
        report, _ = backtest_daily(strategy=policy, **settings)
        equity = (1 + report["return"] - report.cost).cumprod()
        np.testing.assert_allclose(equity, report.account / settings["account"], rtol=1e-8)
        # Qlib can accumulate positions in a different floating-point order
        # across processes. Publish percentage metrics at stable precision.
        results[name] = {
            "net_return_pct": round(float((equity.iloc[-1] - 1) * 100), 8),
            "max_drawdown_pct": round(float((equity / equity.cummax() - 1).min() * 100), 8),
            "net_return_before_final_session_pct": round(float((equity.iloc[-2] - 1) * 100), 8),
            "final_session_return_pct": round(float((equity.iloc[-1] / equity.iloc[-2] - 1) * 100), 8),
        }
        curves[name] = equity
    comparison = pd.DataFrame(curves)
    if comparison.isna().any().any():
        raise RuntimeError("交易对照曲线日期不一致")
    return {
        "start": settings["start_time"], "end": settings["end_time"],
        "account_cny": settings["account"], "top_k": PORTFOLIO_SIZE,
        "decision_every_sessions": horizon, "target_risk_degree": 0.95,
        "cost_rate_per_side": 0.001, "min_cost_cny": 5, "execution": "next_session_close",
        "summary": results,
        "curve": [
            {"date": day.date().isoformat(), **{k: round(float(v), 6) for k, v in point.items()}}
            for day, point in comparison.iterrows()
        ],
    }


def graph_panel(panel, close, graph_path, segments, *, transform=None):
    from final_graph import GraphHistory

    graph = GraphHistory.from_file(graph_path)
    def membership(as_of, symbols):
        groups = graph.categories_at(as_of, symbols)
        return transform(groups) if transform is not None else groups

    examples = {}
    extras = pd.DataFrame({name: long_series(frame).reindex(panel.index)
                           for name, frame in peer_features(close, membership, examples).items()})
    valid = extras.loc[day_mask(extras.index, *segments["valid"])]
    counts = valid.GRAPH_PEERS.gt(0).groupby(level="datetime").sum()
    coverage = float(counts.ge(MIN_VALID_PEER_ROWS).mean())
    status = {
        "status": "trained" if coverage >= 0.50 else "insufficient_validation_coverage",
        "validation_days_with_at_least_five_peer_rows_share": coverage,
        "source_sha256": hashlib.sha256(Path(graph_path).read_bytes()).hexdigest(),
    }
    return panel.join(extras) if coverage >= 0.50 else None, extras, examples, status


def model_inputs(source, work):
    from quant.final_forecast import HORIZON, TRAIN_END, VALID_END, market_close

    close, names, manifest_hash = market_close(source)
    calendar = close.index
    boundaries = {
        "train": (calendar[80].date().isoformat(), TRAIN_END),
        "valid": ("2025-01-01", VALID_END),
        "test": ("2026-01-01", min(TEST_END, calendar[-1].date().isoformat())),
    }
    segments = purged_segments(calendar, boundaries, HORIZON)
    panel = features(source, work, close)
    labels = forward_labels(close, HORIZON)
    inference = day_mask(panel.index, boundaries["test"][0], calendar[-1].date().isoformat())
    return close, names, manifest_hash, segments, panel, labels, inference


def run(source, output, work, graph_path=None):
    from quant.final_forecast import HORIZON, publish

    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    close, names, manifest_hash, segments, panel, labels, inference = model_inputs(source, work)
    close_names = {qlib_symbol(symbol): symbol for symbol in names}
    variants = {"price_volume": panel}
    extras = None
    examples = {}
    graph_status = {"status": "no_graph_snapshot"}
    if graph_path is not None:
        extended, extras, examples, graph_status = graph_panel(panel, close, graph_path, segments)
        if extended is not None:
            variants["with_graph"] = extended
    result, metrics = {}, {}
    for mode, data in variants.items():
        path = work / mode
        path.mkdir(exist_ok=True)
        result[mode], iterations = fit_predict(data, labels, segments, inference, path)
        metrics[mode] = {"boosting_iterations_by_day": iterations, **summarize_forecast(result[mode], labels, segments)}
    backtest = simulate(result, close, segments, HORIZON)
    active = "with_graph" if "with_graph" in result else "price_volume"
    model = "Qlib Alpha158 / LightGBM" + (" + 历史业务同行" if active == "with_graph" else "")
    dates = {}
    for (day, instrument), row in result[active].iterrows():
        symbol = close_names[instrument]
        stock = {
            "symbol": symbol, "name": names[symbol], "score": round(float(row.iloc[-1]), 9),
            "forecast_pct": [round(float(p) * 100, 5) for p in row],
        }
        if active == "with_graph":
            stock["price_volume_forecast_pct"] = [
                round(float(p) * 100, 5) for p in result["price_volume"].loc[(day, instrument)]
            ]
            stock["peer_count"] = int(extras.at[(day, instrument), "GRAPH_PEERS"])
            stock["peer_examples"] = examples.get((day, instrument), [])
            for window in PEER_WINDOWS:
                value = extras.at[(day, instrument), f"GRAPH_PEER_RETURN_{window}"]
                stock[f"peer_return_{window}d_pct"] = round(float(value) * 100, 5) if pd.notna(value) else None
        dates.setdefault(day, []).append(stock)
    return publish(
        output, close, model, dates, {
            "status": "trained_forecasts", "model_variant": active,
            "segments": segments, "metrics": metrics, "historical_graph": graph_status, "backtest": backtest,
            "training": {"feature_set": "Qlib Alpha158", "maximum_rounds": ROUNDS, "seed": 1729,
                         "validation_early_stop_rounds": 12, "graph_peer_return_windows": list(PEER_WINDOWS)},
            "limitations": ["现选 AI 股票池存在事后选样", "当前前复权快照并非历史时点复权版本",
                            "成交模拟缺少历史涨跌停与流动性约束", "曲线是预测累计收益，收益未扣交易费用"],
        },
        manifest_hash, {"score_type": "predicted_five_day_return_fraction", "has_forecast_curve": True},
    )
