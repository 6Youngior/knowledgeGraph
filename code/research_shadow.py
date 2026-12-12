"""Browser projections for the independent shadow experiment. Never read replay.json."""
from shadow_inputs import sessions
from shadow_model import END, TRAIN, TRIAL
from shadow_public import predict_day, settled_through


BASIS = "独立影子实验 · 收盘价岭回归，原版业务图谱。非原 Alpha158，非事前发布或实盘。"


def provenance(result):
    mode = result["retrieval_mode"]
    source = {"archived_derived": "已校验的预测及统计档案，非实时重算。",
              "local_recomputed": "用本地已校验的历史行情重新计算。"}[mode]
    return {"retrieval_mode": mode, "basis": BASIS + source}


def visible_dates(cutoff):
    return list(sessions(TRIAL, min(END, cutoff)))


def signal(data_dir, cutoff, symbols):
    if cutoff not in visible_dates(cutoff):
        raise ValueError("研究日无独立影子信号")
    card = predict_day(cutoff, data_dir)
    if card["as_of"] != cutoff:
        raise ValueError("模型时点不符")
    available = {r["symbol"]: r for r in card["rows"]}
    selected = []
    for symbol in symbols:
        if symbol not in available:
            continue
        row = available[symbol]
        scores = row["forecast_fraction"]
        selected.append({"symbol": symbol, "name": row["name"],
                         "graph_5d_pct": round(100 * scores["with_graph"][4], 7),
                         "close_5d_pct": round(100 * scores["price_only"][4], 7),
                         "frozen_graph_peers": row["peers"],
                         "review_flag": card["market_flags"].get(symbol)})
    return {"as_of": cutoff, **provenance(card), "training_period": TRAIN, "model_digest": card["model_digest"],
            "coverage": card["coverage"], "universe": card["universe"], "rows": selected,
            "missing": [s for s in symbols if s not in available],
            "note": "交易所收盘价，非含分红总收益。仅展示研究日信号中的第五日价格变化估计，不查询结算。"}


def review(data_dir, cutoff):
    days = visible_dates(cutoff)
    if not days:
        raise ValueError("研究日没有独立影子窗口")
    through = days[-1]
    report = settled_through(through, data_dir)
    windows = []
    for row in report["windows"]:
        if row["as_of"] > through:
            raise ValueError("窗口超出时点")
        if row["status"] != "paper_only":
            continue
        if not row["as_of"] < row["entry"] < row["exit"] <= through:
            raise ValueError("结算区间越界")
        windows.append({"signal": row["as_of"], "entry": row["entry"], "exit": row["exit"],
                        "coverage": row["coverage"],
                        **{key: row["trading"][key]["net_return_pct"]
                           for key in ("with_graph", "price_only", "equal_weight")}})
    summary = report["summary"]
    if (len(windows) != summary["scored"] or report["as_of"] != through
            or summary["all_signals"] != len(days) or summary["pending"] + len(windows) != len(days)):
        raise ValueError("影子窗口数量或日期不匹配")
    return {"through": through, **provenance(report), "summary": summary, "windows": windows, "policy": report["policy"],
            "note": "T+1 收盘至 T+5 收盘，扣费后的独立模拟。重叠窗口不能连乘、年化或视为独立样本。"
                    "执行异常需复核，不代表可成交。预测误差为 T 至 T+5 价格变化，与组合持有期不同。"}
