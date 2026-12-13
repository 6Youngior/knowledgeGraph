"""Run research on demand, offline. Never load a saved forecast card or its outcomes.

'Live' describes the computation, not the quotes. The frozen shadow model is
applied to a different, expanded research universe. The earlier experiment's
returns and metrics do NOT carry over to this inference exercise.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import math
from pathlib import Path

from audit_signal_stress import CASH, EXPOSURE, MIN_COST
from final_graph import GraphHistory
from forward_receipt import digest
from market_catalog import expanded_graph
from shadow_ledger import block
from shadow_model import FEATURES, features, infer
from shadow_trial import COEFFICIENTS

# Pi's model-facing MCP text is cut in the middle after 20 KiB. Drop whole
# detail rows (with an explicit count) rather than handing Pi broken JSON.
MAX_BYTES = 19 * 1024
HORIZON = 5
# Verified against the pinned fit, not the later evaluation sample (audit_live_quant.py).
TRAIN_PEER_MAX = 6


def _bounded(result, key, minimum=0):
    def size():
        return len(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False).encode("utf8"))

    rows = result[key]
    while len(rows) > minimum and size() > MAX_BYTES:
        result[f"{key}_truncated"] = True
        rows.pop(0 if key == "windows" else -1)
    if key == "evidence" and size() > MAX_BYTES:
        # Preserve a complete page reference; mark shortened quotations explicitly.
        for item in rows:
            if len(item["quote"]) > 80:
                item["quote"] = item["quote"][:80] + "…"
                item["quote_truncated"] = True
    if size() > MAX_BYTES:
        return _missing(result["requested_as_of"], "计算结果过长，请缩小研究范围。", result["as_of"])
    return result


@dataclass
class _Market:
    graph: GraphHistory
    model: dict
    prices: dict[str, dict[str, float]]
    adjustments: dict[str, str]
    days: list[str]


def _date(ceiling: str, as_of: str) -> str:
    try:
        limit = date.fromisoformat(ceiling).isoformat()
        day = limit if as_of == "latest" else date.fromisoformat(as_of).isoformat()
    except (TypeError, ValueError):
        raise ValueError("请填写 YYYY-MM-DD 格式的研究日或 latest。") from None
    if ceiling != limit or as_of not in ("latest", day) or day > limit:
        raise ValueError("研究日格式错误或晚于当前研究时点。")
    return day


def _category(graph: GraphHistory, business: str) -> str:
    if not isinstance(business, str) or len(business) > 80:
        raise ValueError("请填写业务名称或业务 ID。")

    def clean(s):
        return "".join(s.split()).casefold()

    key = clean(business)
    if not key:
        return ""
    for cid, item in graph.categories.items():
        if key in (clean(cid), clean(item["label"])):
            return cid
    raise ValueError("未识别业务类别。请使用业务图谱中的业务名称或 ID。")


def _symbols(graph, values, minimum, maximum):
    if (not isinstance(values, list) or not minimum <= len(values) <= maximum
            or not all(isinstance(s, str) and 0 < len(s.strip()) <= 40 for s in values)):
        raise ValueError(f"请提供 {minimum} 至 {maximum} 只股票的简称或证券代码。")
    resolved = graph.resolve_symbols(values)
    if len(resolved) != len(values):
        raise ValueError("股票有重复，请核对简称和代码。")
    return resolved


def _market(data_dir: Path, cutoff: str) -> _Market:
    graph = expanded_graph(data_dir)
    for report in graph.reports.values():
        published, available = report["published_at"], report["available_at"]
        if available > cutoff:
            continue
        if (published > available or date.fromisoformat(published).isoformat() != published
                or date.fromisoformat(available).isoformat() != available):
            raise ValueError("披露日或可见日无效。")
    model = json.loads((data_dir / "shadow_trial/frozen_model.json").read_bytes())
    if digest(model) != COEFFICIENTS or model["features"] != list(FEATURES):
        raise ValueError("收盘价模型版本校验失败。")
    prices, adjustments, calendar = {}, {}, set()
    for filename in ("rotation.json", "market_prices_history.json"):
        series = json.loads((data_dir / filename).read_bytes())["series"]
        for symbol, item in series.items():
            if symbol not in graph.companies:  # exclude HK-only sessions
                continue
            if symbol in prices or item["field"] not in ("day", "qfqday"):
                raise ValueError("证券代码重复或行情口径未知。")
            adjustments[symbol] = "前复权" if item["field"] == "qfqday" else "普通日线"
            seen = set()
            values = prices[symbol] = {}
            for day, close in item["closes"]:
                if day > cutoff:
                    continue
                if date.fromisoformat(day).isoformat() != day or day in seen:
                    raise ValueError("行情日期无效或有重复。")
                seen.add(day)
                if filename == "rotation.json":  # same base A-share calendar as business_peers
                    calendar.add(day)
                if type(close) in (int, float) and math.isfinite(close) and close > 0:
                    values[day] = close
    return _Market(graph, model, prices, adjustments, sorted(calendar))


def _missing(requested, reason, price_day=None):
    return {"status": "unavailable", "requested_as_of": requested, "as_of": price_day or requested,
            "price_as_of": price_day, "reason": reason}


def _prepare(data_dir, ceiling, as_of, lookback=0):
    requested = _date(ceiling, as_of)
    try:
        market = _market(Path(data_dir), requested)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None, _missing(requested, "本地图谱、行情或模型缺失或未通过校验；无法重算。")
    days = market.days
    if len(days) < lookback + 21 or days[-1 - lookback] <= market.model["last_label_allowed"]:
        return None, _missing(requested, "训练标签截止后没有足够的日线和完整计算窗口。",
                              days[-1] if days else None)
    day = days[-1]
    lag = (date.fromisoformat(requested) - date.fromisoformat(day)).days
    if lag > 7 and as_of != "latest":
        return None, _missing(requested, "最近行情已滞后超过 7 天，无法按指定日计算；可指定已归档交易日。",
                              day)
    info = {
        "status": "ok", "requested_as_of": requested, "as_of": day, "price_as_of": day,
        "date_note": f"截至 {day} 收盘；距请求日 {lag} 个自然日。" if lag else f"截至 {day} 收盘。",
        "computation": "on_demand", "model": {
            "method": "收盘价岭回归，分别计算含图谱同行特征和仅收盘价两个模型",
            "schema": market.model["schema"], "sha256": COEFFICIENTS,
            "train": market.model["train"], "last_label_allowed": market.model["last_label_allowed"],
            "training_peer_count_range": [0, TRAIN_PEER_MAX],
            "warning": ("实验性对照，未经方向校准。正值不代表大概率上涨。"
                        "同行均值不变时，单是同行数量增加也会抬高估算；超出训练范围属外推。"),
        },
        "basis": ("腾讯日线归档（非实时、前复权为事后快照，部分普通日线）；"
                  "披露按日末可见，不保证当日收盘瞬间已公开。"
                  "用原 38 股池训练的固定参数在扩展图谱上重算，不是原量价模型或已经发布的预测。"
                  "存在事后选样及复权修订偏差；业务关联不代表因果。"),
    }
    return market, info


def _signal(market, index):
    """Build only features observable through this particular signal close."""
    day = market.days[index]
    if day <= market.model["last_label_allowed"]:
        raise ValueError("日期与训练期重叠。")
    frame = features(market.prices, market.graph, market.days, index)
    return frame, market.graph.categories_at(day)


def _attribution(model, values):
    """Linear decomposition vs the other fit, not a causal effect of adding the graph."""
    beta = model["coefficients"]
    z = [(x - mu) / sd for x, mu, sd in zip(values, model["mean"], model["sd"])]
    graph = [100 * x * b[-1] for x, b in zip(z, beta["with_graph"])]
    price = [100 * x * b[-1] for x, b in zip(z, beta["price_only"])]
    return {"own_refit": round(math.fsum(graph[:4]) - math.fsum(price), 7),
            **{key: round(value, 7) for key, value in zip(FEATURES[4:], graph[4:])}}


def _predict(model, signal, symbol, category, peers=None):
    """Never silently switch requested peers, impute zero as a quote, or invent a graph effect."""
    frame, memberships = signal
    if symbol not in frame:
        return None, "个股缺少连续 21 个交易日收盘价。"
    categories = memberships.get(symbol, set())
    if category:
        categories = categories.intersection({category})
    if not categories:
        return None, "研究日未找到该股在所查业务下的有效披露。"
    candidates = {other for other, tags in memberships.items() if other != symbol and tags & categories}
    if peers is not None:
        if not set(peers) <= candidates:
            return None, "指定同行中有公司与该股无当日可核验的共同业务。"
        candidates = set(peers)
        if not candidates <= frame.keys():
            return None, "指定同行缺少连续 21 个交易日收盘价。"
    selected = sorted(candidates & frame.keys())
    if not selected:
        return None, "没有同时具备同业证据和连续 21 个交易日收盘价的同行。"
    own = frame[symbol][0][:4]
    means = tuple(math.fsum(frame[s][0][j] for s in selected) / len(selected) for j in (1, 2))
    values = own + means + (len(selected),)
    paths = {mode: [round(v * 100, 7) for v in infer(model, values, mode)]
             for mode in ("price_only", "with_graph")}
    if not all(math.isfinite(v) for series in paths.values() for v in series):
        raise ValueError("预测结果非有限值。")
    return {
        "symbol": symbol, "peers": selected, "missing_peer_prices": sorted(candidates - frame.keys()),
        "forecast_pct": paths["with_graph"], "price_only_forecast_pct": paths["price_only"],
        "with_graph_5d_pct": paths["with_graph"][-1], "price_only_5d_pct": paths["price_only"][-1],
        "graph_minus_price_pp": round(paths["with_graph"][-1] - paths["price_only"][-1], 7),
        "attribution_5d_pp": _attribution(model, values),
        "peer_count_extrapolated": len(selected) > TRAIN_PEER_MAX,
        "inputs": {key: round(value, 10) for key, value in zip(FEATURES, values)},
    }, None


def _proof(graph, day, memberships, row, category):
    """Attach one page pair per peer, not an inference about supply or shipment."""
    symbol = row["symbol"]
    for peer in row["peers"]:
        cid = category or min(memberships[symbol] & memberships[peer])
        proof = graph.business_evidence(day, cid, [symbol, peer])
        for s in (symbol, peer):
            source = proof[s]
            if not (source["published_at"] <= source["available_at"] <= day):
                raise ValueError("同业证据超出研究时点。")
            yield (s, cid), {"symbol": s, "name": graph.companies[s]["name"], "category_id": cid,
                             "category": graph.categories[cid]["label"], **source}


def live_forecast(data_dir: Path, ceiling: str, as_of: str, symbols: list[str],
                  peers: list[str] | None = None, business: str = "") -> dict:
    """Compute cumulative T+1…T+5 returns from the effective signal close (in percent)."""
    market, info = _prepare(data_dir, ceiling, as_of)
    if market is None:
        return info
    graph, day = market.graph, info["as_of"]
    targets = _symbols(graph, symbols, 1, 6)
    selected = _symbols(graph, peers, 1, 12) if peers is not None else None
    if selected and set(selected).intersection(targets):
        raise ValueError("目标股票不能同时作为自己指定的同行。")
    category = _category(graph, business)
    signal = _signal(market, len(market.days) - 1)
    predictions, excluded, primary, sources = [], [], {}, {}
    for symbol in targets:
        row, reason = _predict(market.model, signal, symbol, category, selected)
        if row is None:
            excluded.append({"symbol": symbol, "reason": reason})
            continue
        row.update(name=graph.companies[symbol]["name"], adjustment=market.adjustments[symbol],
                   close=market.prices[symbol][day],
                   peer_names=[graph.companies[s]["name"] for s in row["peers"]])
        for index, (key, source) in enumerate(_proof(graph, day, signal[1], row, category)):
            sources[key] = source
            if index < 2:
                primary[key] = source
        predictions.append(row)
    if not predictions:
        return {**_missing(info["requested_as_of"], "没有满足约束的预测对象。", day), "excluded": excluded}
    # Guarantee at least one two-sided citation per target, even in a long comparison.
    evidence = list({**primary, **sources}.values())
    used = {s for row in predictions for s in [row["symbol"], *row["peers"]]}
    ordinary = sorted(s for s in used if market.adjustments[s] == "普通日线")
    return _bounded({
        **info, "status": "partial" if excluded else "ok", "predictions": predictions, "excluded": excluded,
        "business": category, "peer_mode": "specified" if selected else "all_eligible",
        "feature_start": market.days[-21], "ordinary_close_symbols": ordinary,
        "units": ("预测为相对研究日收盘的累计涨跌百分比，不是上涨概率。inputs 为小数收益及波动、同行股数。"
                  "五日模型差（百分点）≈ 自身特征系数变化 own_refit + 同行 5 日、20 日、数量三个标准化项。"),
        "evidence": evidence[:18], "evidence_count": len(evidence), "evidence_truncated": len(evidence) > 18,
        "calculation_id": digest([day, COEFFICIENTS, category, predictions, evidence]),
    }, "evidence", minimum=len(primary))


def _plan(market, index, candidates, category, k):
    """Fix all three portfolios with the same eligible names *before* pricing exits."""
    signal = _signal(market, index)
    rows = []
    for symbol in candidates:
        row, _ = _predict(market.model, signal, symbol, category)
        if row is not None:
            rows.append(row)
    day = market.days[index]
    plan = {"signal": day, "eligible": len(rows),
            "peer_count_extrapolated": sum(r["peer_count_extrapolated"] for r in rows)}
    if len(rows) <= k:
        plan["status"] = "cash"
        return plan, {}

    def top(field):
        return [row["symbol"] for row in sorted(rows, key=lambda r: (-r[field], r["symbol"]))[:k]]

    plan.update(status="invested", with_graph=top("with_graph_5d_pct"), price_only=top("price_only_5d_pct"))
    return plan, {"with_graph": plan["with_graph"], "price_only": plan["price_only"],
                  "equal_weight": sorted(r["symbol"] for r in rows)}


def _round_trip(cash, selected, days, prices, bps):
    """Enter once on T+1, mark every held close, exit fully on T+5; no margin."""
    if not selected:
        return [cash] * len(days), 0.0

    def fee(amount):
        return max(MIN_COST, amount * bps / 10000) if bps else 0.0

    nominal = cash * EXPOSURE / len(selected)
    units = {s: nominal / prices[s][days[0]] for s in selected}
    costs = len(selected) * fee(nominal)
    remaining = cash * (1 - EXPOSURE) - costs
    if remaining < 0:
        raise ValueError("组合现金不足以覆盖费用。")
    marks = []
    for day in days:
        values = [q * prices[s][day] for s, q in units.items()]
        marks.append(remaining + math.fsum(values))
    exit_cost = math.fsum(fee(v) for v in values)
    marks[-1] -= exit_cost
    return marks, costs + exit_cost


def _ledger(market, plans, mode, bps):
    cash = peak = float(CASH)
    costs = drawdown = 0.0
    orders = review_orders = 0
    prior = {b: a for a, b in zip(market.days, market.days[1:])}
    nav = [1.0]
    for sessions, selection in plans:
        selected = selection.get(mode, [])
        # Screen only *after* fixing all portfolios. Adjusted closes are not an
        # order book. A suspect fill is reported, never silently dropped.
        for symbol in selected:
            p = market.prices[symbol]
            for day, side in ((sessions[0], "buy"), (sessions[-1], "sell")):
                before, now = round(p[prior[day]] * 100), round(p[day] * 100)
                if min(before, now) <= 0 or block(symbol, before, now, None, side):
                    review_orders += 1
        marks, fee = _round_trip(cash, selected, sessions, market.prices, bps)
        for marked in marks:
            peak = max(peak, marked)
            drawdown = min(drawdown, marked / peak - 1)
        cash = marks[-1]
        orders += 2 * len(selected)
        costs += fee
        nav.append(round(cash / CASH, 9))
    return {"net_return_pct": round((cash / CASH - 1) * 100, 6),
            "max_drawdown_pct": round(drawdown * 100, 6), "cost_cny": round(costs, 2),
            "net_change_cny": round(cash - CASH, 2), "orders": orders, "nav": nav,
            "orders_needing_review": review_orders}


def live_backtest(data_dir: Path, ceiling: str, as_of: str, symbols: list[str] | None = None,
                  business: str = "", lookback: int = 60, top_k: int = 1, cost_bps: int = 10) -> dict:
    """Simulate non-overlapping, after-fee historical selection; no brokerage or arbitrary code."""
    if type(lookback) is not int or not 5 <= lookback <= 120 or lookback % HORIZON:
        raise ValueError("回测交易日数需在 5 至 120 之间且为 5 的倍数。")
    if type(top_k) is not int or not 1 <= top_k <= 10:
        raise ValueError("选股数量须是 1 至 10 的整数。")
    if type(cost_bps) is not int or not 0 <= cost_bps <= 100:
        raise ValueError("单边费率须是 0 至 100 的整数，单位为基点。")
    market, info = _prepare(data_dir, ceiling, as_of, lookback)
    if market is None:
        return info
    category = _category(market.graph, business)
    if symbols is None and not category:
        raise ValueError("请指定业务类别或候选股票。")
    candidates = sorted(market.graph.companies if symbols is None else _symbols(market.graph, symbols, 2, 12))
    if len(candidates) <= top_k:
        raise ValueError("候选数量需要多于选股数量，才能比较两种排序。")

    days = market.days
    start = len(days) - 1 - lookback
    windows, plans = [], []
    for i in range(start, len(days) - 1, HORIZON):
        row, selected = _plan(market, i, candidates, category, top_k)
        held = days[i + 1:i + HORIZON + 1]
        row.update(entry=held[0], exit=held[-1])
        windows.append(row)
        plans.append((held, selected))
    count = sum(bool(selected) for _, selected in plans)
    if not count:
        return _missing(info["requested_as_of"], "各期可核验且有足够行情的候选都不足，未模拟交易。", days[-1])
    # Never remove a security because its later price is missing. Include the
    # equal-weight baseline in this check so all methods face exactly the same periods.
    for held, selected in plans:
        for symbol in selected.get("equal_weight", []):
            for day in held:
                if day not in market.prices[symbol]:
                    return _missing(info["requested_as_of"], f"{symbol} 于 {day} 缺少收盘价，整段不计收益。",
                                    days[-1])
    results = {mode: _ledger(market, plans, mode, cost_bps)
               for mode in ("with_graph", "price_only", "equal_weight")}
    rules = {"top_k": top_k, "cost_bps": cost_bps, "min_cost_cny": MIN_COST if cost_bps else 0,
             "initial_cash_cny": CASH, "exposure": EXPOSURE, "lookback": lookback,
             "business": category, "symbols": candidates if symbols else None}
    return _bounded({
        **info, "rules": rules, "results": results,
        "dates": [days[start]] + [row["exit"] for row in windows],
        "graph_minus_price_pp": round(results["with_graph"]["net_return_pct"]
                                      - results["price_only"]["net_return_pct"], 6),
        "windows": windows, "window_count": len(windows), "windows_truncated": False,
        "invested_windows": count, "cash_windows": len(windows) - count,
        "extrapolated_candidate_windows": sum(w["peer_count_extrapolated"] for w in windows),
        "calculation_id": digest([COEFFICIENTS, rules, windows, results]),
        "method": ("每 5 个交易日按信号日收盘时可见的业务、同行及连续 21 日行情筛选；"
                   "候选名单只限制可选股票，同行来自当日完整业务图谱。"
                   "同池比较两模型的五日预测前 K 名及全体等权；同分按代码，候选不多于 K 则持币。"
                   "T+1 收盘等权买入、T+5 收盘全部卖出，持有 4 个收盘区间；逐单双边扣费，费率 0 不收费。"
                   "净值为起点及每期末，回撤按逐日净值计算。同行数外推按候选×窗口计数。"
                   "待复核订单仅按归档收盘粗筛价格边界，不改变模拟成交；零条也不代表能成交。"
                   "允许零股，未模拟涨跌停、冲击或成交限制，非实盘。若明细截断，仅保留最近几期；统计仍覆盖所有窗口。"),
    }, "windows", minimum=1)
