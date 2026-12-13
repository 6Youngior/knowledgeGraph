"""Deterministic, display-only views built from allowed tool results, never model prose."""
from __future__ import annotations


def table(title, fields, rows, source):
    columns = [{"key": key, "label": label, **({"unit": unit[0]} if unit else {})}
               for key, label, *unit in fields]
    return {"type": "table", "title": title, "source": source, "columns": columns,
            "rows": [{col["key"]: row.get(col["key"]) for col in columns} for row in rows]}


def chart(kind, title, labels, series, unit, source):
    return {"type": kind, "title": title, "labels": labels, "unit": unit, "source": source,
            "series": [{"name": name, "values": values} for name, values in series]}


def business_graph(rows):
    nodes, edges = {}, {}
    for row in rows:
        company = "company:" + row["symbol"]
        nodes[company] = {"id": company, "label": row["name"], "kind": "company"}
        for item in row["sources"]:
            business = "business:" + item["business"]
            nodes[business] = {"id": business, "label": item["business"], "kind": "business"}
            edges[company, business] = {"source": company, "target": business,
                                        "label": f"第 {item['source']['page']} 页"}
    return {"type": "graph", "title": "财报披露的业务关系", "source": "研究日可见的财报业务摘录",
            "nodes": list(nodes.values()), "edges": list(edges.values())}


def price_caption(window):
    if not window["price_window_available"]:
        return "当前研究日缺少五日行情窗口，仅展示可见财报"
    return f"行情 {window['start_date']} 至 {window['end_date']}"


def views(name, args, data):
    """Yield a compact set of typed views. Never fill missing values with zero."""
    company = ("name", "公司")
    trailing = ("five_day_change_pct", "过去五日", "%")
    if name in {"industry_evidence", "read_industry_evidence"} and data["rows"]:
        yield table("研究日可见的产业关系",
                    [("company", "主体"), ("relation", "关系"), ("target", "业务 / 产品"), ("available_at", "可见日")],
                    data["rows"], data["boundary"])
    elif name == "search_disclosure_pages":
        if data["rows"]:
            yield table("公告原文检索", [("company", "主体"), ("page", "PDF 页"),
                        ("published_on", "披露日"), ("quote", "原文窗口")], data["rows"], data["boundary"])
    elif name == "shadow_signal":
        rows = data["rows"]
        if rows:
            yield chart("bar", "独立影子模型 · 第五日预测", [r["name"] for r in rows],
                        [("收盘价与原版图谱", [r["graph_5d_pct"] for r in rows]),
                         ("仅收盘价", [r["close_5d_pct"] for r in rows])], "%", data["basis"])
            yield table(f"收盘后 · 全池可推算 {data['coverage']}/{data['universe']} 家",
                        [company, ("graph_5d_pct", "含图谱", "%"), ("close_5d_pct", "仅收盘价", "%"),
                         ("peers", "原图谱同行", "家")],
                        [{**r, "peers": len(r["frozen_graph_peers"])} for r in rows], data["note"])
    elif name == "shadow_review":
        info = data["summary"]
        yield table(f"独立影子窗口 · 截至 {data['through']}", [("all_signals", "信号日"),
                    ("scored", "已结算"), ("pending", "未到期"), ("graph_ahead_of_price", "含图谱胜仅价格")],
                    [info], data["basis"])
        if data["windows"]:
            stats = [{"name": label, **info[key]} for key, label in (
                ("with_graph", "收盘价与原图谱"), ("price_only", "仅收盘价"), ("equal_weight", "同池等权"))]
            yield table("各窗口扣费后净收益 · 不连乘", [("name", "策略"),
                        ("mean_independent_return_pct", "窗口均值", "%"), ("positive_windows", "盈利窗口"),
                        ("execution_review_windows", "成交待复核")], stats, data["note"])
            yield table("逐窗结算 · 第 1 至 5 日收盘", [("signal", "信号日"), ("entry", "建仓日"), ("exit", "结算日"),
                        ("coverage", "股票数"), ("with_graph", "含图谱", "%"), ("price_only", "仅收盘价", "%"),
                        ("equal_weight", "同池等权", "%")], data["windows"], "独立历史模拟，非累计收益。")
    elif name == "optical_event":
        if "event" not in data:
            if data["events"]:
                yield table("光通信 · 研究日已公开的事件", [("event_date", "公开日"),
                            ("title", "事件"), ("event_id", "案例编号")], data["events"], "本地案例档案")
        else:
            yield table("光通信 · 事件前最后一交易日可查的业务",
                        [("company", "公司"), ("role_label", "有证据的业务")],
                        data["companies"], "业务披露不能证明与该事件有订单或交易关系。")
    elif name == "event_path" and data["found"]:
        yield table(f"{data['model']} → {data['product']} → {data['name']} · 自 {data['available_at']} 可核验",
                    [("relation", "环节"), ("quote", "原文"), ("publisher", "来源"),
                     ("published_at", "发布日"), ("available_at", "正文可查日"), ("url", "原文链接")],
                    data["rows"], data["basis"])
    elif name == "screen_forecast":
        rows = data["rows"]
        label = f"{data['business']} · 同业 {data['eligible_count']} 家，双模型覆盖 {data['covered_count']} 家"
        if rows:
            yield table(label, [("rank", "名次"), company, ("graph_5d_pct", "图谱与量价", "%"),
                        ("price_volume_5d_pct", "仅量价", "%"), ("baseline_rank", "仅量价名次"), ("page", "原文页")],
                        [{**r, "page": r["source"]["page"]} for r in rows], data["basis"])
            yield chart("bar", "第五日累计预测 · 业务内排序", [r["name"] for r in rows],
                        [("图谱与量价", [r["graph_5d_pct"] for r in rows]),
                         ("仅量价", [r["price_volume_5d_pct"] for r in rows])], "%", data["basis"])
        else:
            yield table(label, [("pool_size", "固定样本", "家"), ("eligible_count", "已核实业务", "家"),
                        ("covered_count", "可排名", "家")], [data], data["basis"])
    elif name == "compare_forecast":
        rows = data["rows"]
        if not rows:
            return
        if args.get("include_path"):
            # Group pairs to keep the legend readable, using only the five stored estimates.
            for i in range(0, len(rows), 2):
                series = []
                for row in rows[i:i + 2]:
                    series += [(row["name"] + " · 图谱与量价", row["graph_path_pct"]),
                               (row["name"] + " · 仅量价", row["price_volume_path_pct"])]
                yield chart("line", "五日累计预测 · 相对研究日收盘", ["T+1", "T+2", "T+3", "T+4", "T+5"],
                            series, "%", data["basis"])
        else:
            yield chart("bar", "第五日累计预测 · 收盘后归档", [r["name"] for r in rows],
                        [("图谱与量价", [r["graph_5d_pct"] for r in rows]),
                         ("仅量价", [r["price_volume_5d_pct"] for r in rows])], "%", data["basis"])
        yield table("相同股票的模型分歧", [company, ("graph_5d_pct", "图谱与量价", "%"),
                    ("price_volume_5d_pct", "仅量价", "%"), ("delta", "差值", "百分点")],
                    [{**row, "delta": round(row["graph_5d_pct"] - row["price_volume_5d_pct"], 6)
                      if None not in (row["graph_5d_pct"], row["price_volume_5d_pct"]) else None}
                     for row in rows], "图谱与量价预测减去仅量价预测")
    elif name == "research_scope":
        yield table("研究范围 · 固定样本而非全市场", [("pool_size", "样本公司", "家"),
                    ("covered", "有可见业务证据", "家"), ("forecast_days", "归档预测日", "天"),
                    ("evidence_days", "证据回看", "天")], [data], "只统计不晚于研究日的记录")
        yield table("分项覆盖 · 研究日可查", [("dimension", "核验项"), ("count", "覆盖", "家"), ("gaps", "缺项")],
                    [{**r, "gaps": "、".join(r["missing"]) or "无"} for r in data["coverage"]],
                    "分母为同一固定样本。缺项代表档案中未核实，非公司未经营或未披露。")
        if data["businesses"]:
            yield table("可查细分业务", [("business", "业务"), ("count", "公司数"), ("names", "公司")],
                        [{**group, "names": "、".join(group["companies"])} for group in data["businesses"]],
                        "同一公司可出现在多个业务，数量不可相加")
    elif name == "business_graph":
        yield business_graph(data["rows"])
        facts = [{"name": r["name"], "business": i["business"], "page": i["source"]["page"],
                  "available": i["source"]["available_at"]} for r in data["rows"] for i in r["sources"]]
        if facts:
            yield table("公司与业务 · 逐条出处", [company, ("business", "业务"), ("available", "可用日"),
                        ("page", "页码")], facts, "同一业务不能证明彼此有供货或交易关系")
    elif name == "market_history":
        dates, stocks = data["dates"], data["stocks"]
        if not dates:
            return
        basis = "、".join(dict.fromkeys(r["adjustment"] for r in stocks))
        if len({r["adjustment"] for r in stocks})>1:
            basis = "、".join(r["name"] + r["adjustment"] for r in stocks)
        source = f"{data['source']} · {basis} · {dates[0]} 至 {dates[-1]} · 首日为基准"
        yield chart("line", "区间累计涨跌", dates,
                    [(r["name"], r["change_pct"]) for r in stocks], "%", source)
        yield table(f"回看 {data['lookback']} 个交易日", [company, ("window_return_pct", "区间涨跌", "%"),
                    ("max_drawdown_pct", "最大回撤", "%")], stocks, source)
    elif name == "peer_evidence" and data:
        yield business_graph([{"symbol": row["source"]["symbol"], "name": row["name"],
                               "sources": [{"source": row["source"], "business": args["business"]}]} for row in data])
        yield table("业务证据与过去五日表现", [company, ("past_5d_pct", "过去五日", "%"),
                    ("available", "可用日"), ("page", "页码")],
                    [{**r, "available": r["source"]["available_at"], "page": r["source"]["page"]} for r in data],
                    price_caption(data[0]) + " · 不是预测")
    elif name == "peer_financials":
        rows = [{"name": r["name"], "revenue": r["revenue"]["amount_cny"],
                 "profit": r["parent_net_profit"]["amount_cny"], "parent_margin_pct": r["parent_margin_pct"],
                 "five_day_change_pct": r["five_day_change_pct"]} for r in data["ranked"]]
        rows.extend({"name": r["name"], "five_day_change_pct": r["five_day_change_pct"]}
                    for r in data["without_financials"])
        if rows:
            yield table(f"{data['business']} · {data['period_end']} 合并报表",
                        [company, ("parent_margin_pct", "归母净利率", "%"),
                         ("revenue", "营业收入", "元"), ("profit", "归母净利润", "元"), trailing], rows,
                        "归母净利润 ÷ 营业收入 · " + price_caption(data))
    elif name == "filing_trend":
        yield table(f"{data['period_end']} 与 {data['prior_period_end']} 同期对比", [company,
                    ("revenue_yoy_pct", "营收同比", "%"), ("profit_yoy_pct", "归母净利润同比", "%"),
                    ("margin_delta_pp", "归母净利率变化", "百分点"), ("profit_state", "基数说明")],
                    data["rows"], data["basis"])
        detail = [{"name": row["name"], "period": r["period_end"], "available": r["available_at"],
                   "revenue": r["revenue"]["amount_cny"] if r["revenue"] else None,
                   "profit": r["parent_net_profit"]["amount_cny"] if r["parent_net_profit"] else None}
                  for row in data["rows"] for r in row["filings"]]
        yield table("原始合并报表 · 对应披露日", [company, ("period", "报告期"), ("available", "可见日"),
                    ("revenue", "营收", "元"), ("profit", "归母净利润", "元")],
                    detail, "缺失表示在研究日可查档案中未核实，不能按零计算。")
    elif name == "filing_metrics":
        rows = data["rows"]
        if len(rows) > 1 and any(r["revenue"] for r in rows):
            labels = [r["name"] + " " + (r["period"] or "无可见报告") for r in rows]
            amounts = [round(float(r["revenue"]["amount_cny"]) / 1e8, 6) if r["revenue"] else None for r in rows]
            yield chart("bar", "最近可见营业收入" + (" · 报告期不同" if data["mixed_periods"] else ""),
                        labels, [("营业收入", amounts)], "亿元",
                        "报告期不同，不能直接比较或排名。" if data["mixed_periods"] else "合并报表 · 原始金额见表")
        facts = []
        for row in rows:
            for key, label in (("revenue", "营业收入"), ("parent_net_profit", "归母净利润")):
                value = row[key]
                facts.append({**row, "metric": label, "amount_cny": value["amount_cny"] if value else None,
                              "page": value["source"]["page"] if value else None})
        yield table("最近可见的合并报表", [company, ("period", "报告期"), ("available_at", "可见日"),
                    ("metric", "指标"), ("amount_cny", "金额", "元"), ("page", "页码")], facts, data["basis"])
    elif name == "benchmark":
        studies = data["studies"]
        peer = studies.get("peer_financial")
        if peer:
            matched = peer["same_quality"]
            yield table("同业财务题 · 准确率与核查量", [("method", "方法"), ("correct", "整题答对"),
                        ("pages", f"共同答对 {matched['questions']} 题", "页")],
                        [{"method": title, "correct": f"{peer['correct'][key]}/{peer['questions']}",
                          "pages": matched["pages"][key]}
                         for key, title in (("graph", "图谱与报表"), ("bm25", "BM25 与原表"))],
                        "首轮评测 · 核查页按 PDF 去重，不是 token 或耗时")
        workflow = studies.get("workflow")
        if workflow:
            yield table("历史同行筛选 · 独立题组", [("method", "方法"), ("correct", "整题答对")],
                        [{"method": title, "correct": f"{workflow['correct'][key]}/{workflow['questions']}"}
                         for key, title in (("graph", "图谱与行情"), ("rag", "BM25 RAG"), ("codex", "直接查档"))],
                        "归档实验 · 此处的 RAG 包含模型生成")
        if audit := data.get("audit"):
            rows = [{"name": label, "correct": f"{audit['summary'][key]['complete']}/{audit['tasks']}",
                     "verified": f"{audit['summary'][key]['verified_correct']}/{audit['expected_count']}"}
                    for key, label in (("rag", "归档 RAG"), ("graph", "首版图谱"), ("union", "两份结果取并集"))]
            yield table("事后补漏 · 复用固定答卷", [("name", "方法"), ("correct", "整题答对"),
                        ("verified", "有出处的正确入选")], rows, "不是新模型运行，不是独立测试，不能据此推断节约模型开销")
    elif name == "backtest":
        windows = data["closed_windows"]
        if windows:
            yield table("已结束区间 · 扣费后模拟表现", [("window", "模拟区间"), ("label", "组合"),
                        ("net_return_pct", "净收益", "%"), ("max_drawdown_pct", "最大回撤", "%")],
                        [{**row, "window": f"{w['start']} 至 {w['end']}"} for w in windows for row in w["rows"]],
                        "时序图谱回测 · 分段展示，不是实盘或年化收益")

        if audit := data.get("audit"):
            rows = [{"fee_bps": g["fee_bps"], "tie": "代码顺序" if g["tie"] == "code" else "平分权重",
                     "median": g["graph_median_pct"], "positive": f"{g['positive']}/{g['offset_count']}",
                     "ahead": f"{g['ahead_of_price']}/{g['offset_count']}"} for g in audit["groups"]]
            yield table("独立压力测试 · 首版图谱换仓起点", [("fee_bps", "单边费用", "bp"), ("tie", "并列处理"),
                        ("median", "净收益中位数", "%"), ("positive", "正收益"), ("ahead", "胜量价")], rows,
                        f"{audit['first_signal']} 至 {audit['exit']} · 非上表原组合，重叠起点不是独立样本")


def warnings(name, data):
    if name == "search_disclosure_pages" and not data["rows"]:
        yield {
            "archive_unavailable": "本机尚未建立精选公告全文索引，无法补查这一项。",
            "no_visible_documents": "研究日与指定证券／公告范围内，没有可见的已索引公告。",
            "not_found": "可见公告中未找到匹配片段，不能据此断定未披露。",
        }[data["status"]]
    if name == "shadow_signal":
        yield data["basis"]
        if data["missing"]:
            yield "行情衔接或覆盖不足，未出分：" + "、".join(data["missing"])
        for row in data["rows"]:
            if row["review_flag"]:
                yield row["name"] + "：当日交易状态或公司行为需复核。"
    if name == "shadow_review":
        if not data["windows"]:
            yield "截至 " + data["through"] + " 尚无可结算的完整影子窗口。"
        else:
            yield "存在重叠持仓，不能将窗口收益连乘或解释为稳定超额收益。"
    if name == "filing_metrics":
        if data["mixed_periods"]:
            yield "各公司的最新可查报告期不同，不能直接比较或排名。"
        for row in data["rows"]:
            if not row["period"]:
                yield row["name"] + "：研究日尚无可核验报表。"
            else:
                missing = [label for key, label in (("revenue", "营业收入"), ("parent_net_profit", "归母净利润"))
                           if row[key] is None]
                if missing:
                    yield row["name"] + "：缺少可核验的" + "、".join(missing) + "。"

    if name == "filing_trend":
        for row in data["rows"]:
            for record in row["filings"]:
                if not record["revenue"] or not record["parent_net_profit"]:
                    yield f"{row['name']} {record['period_end']} 合并报表缺少可核验的指标，相关比较留空。"
    if name in {"peer_evidence", "peer_financials"} and data:
        window = data[0] if name == "peer_evidence" else data
        if not window["price_window_available"]:
            yield price_caption(window) + "。"
        elif name == "peer_evidence" and any(row["past_5d_pct"] is None for row in data):
            yield "部分公司的行情端点缺失，五日涨跌留空。"
        elif name == "peer_financials" and any(row["five_day_change_pct"] is None
                                                for row in data["ranked"] + data["without_financials"]):
            yield "部分公司的行情端点缺失，五日涨跌留空。"
    if name in {"backtest", "benchmark"}:
        if data.get("audit_error"):
            yield data["audit_error"]
        if audit := data.get("audit"):
            yield from audit["limitations"]
    if name == "event_path" and not data["found"]:
        yield data["basis"]
    if name == "screen_forecast":
        if not data["eligible_count"]:
            yield "固定样本内暂无该业务的可见财报证据，未作排名。"
        if not data["forecast_available"]:
            recent = "、".join(data["recent_visible_dates"])
            yield "研究日无原模型预测，未改用其他日期。" + (f"此前可查：{recent}。" if recent else "")
        elif data["missing"]:
            yield "因缺少完整预测未参与排名：" + "、".join(r["name"] for r in data["missing"])
        if data["omitted_ties"]:
            yield "与末位展示公司预测并列、按代码顺序未展开：" + "、".join(data["omitted_ties"])
    if name == "compare_forecast":
        if any(None in r.get(k, []) for r in data["rows"] for k in ("graph_path_pct", "price_volume_path_pct")):
            yield "部分预测路径不完整，缺失点不插值、不按零处理。"
        if data["missing"]:
            yield "缺少当日预测：" + "、".join(data["missing"])
        if any(not r["sources"] for r in data["rows"]):
            yield "部分股票没有当前可用的业务披露，不能据此断定是同行。"
    elif name == "research_scope" and not data["forecast_available"]:
        recent = "、".join(data["recent_visible_dates"])
        yield "研究日无原模型预测。" + (f"此前可查：{recent}。" if recent else "此前也无可用预测。")
        if data["recent_shadow_dates"]:
            yield "独立影子实验最近可查日期：" + "、".join(data["recent_shadow_dates"]) + "，与原模型分开。"

    elif name == "business_graph":
        if data["without_evidence"]:
            yield "未查到该研究日的有效披露：" + "、".join(data["without_evidence"])
        if len(data["rows"]) > 1 and not data["common_business"]:
            yield "在当前图谱内未验证所有候选共有的业务，这不代表实际业务一定不同。"
    elif name == "market_history":
        if data["status"] == "unavailable":
            yield data["note"]
            return
        if data["status"] == "stale":
            yield "行情归档仅到 " + data["price_as_of"] + "，不能代表研究日走势。"
        elif data["status"] == "weekend":
            yield "研究日为周末，最近可见交易日为 " + data["price_as_of"] + "。"
        if not data["full_calendar"]:
            yield "可用交易日不足指定窗口，仅展示已有走势。"
        if any(None in row["close"] for row in data["stocks"]):
            yield "部分交易日缺失，未填补价格，相关最大回撤留空。"
    elif name == "peer_financials":
        if data["without_financials"]:
            yield "缺少指定期间可用的财务指标：" + "、".join(r["name"] for r in data["without_financials"])
        if data["without_evidence"]:
            yield "未找到该业务的可见证据：" + "、".join(data["without_evidence"])
        if data["truncated"]:
            yield f"共匹配 {data['eligible_count']} 家，部分未展示，请缩小候选范围。"
    elif name == "backtest":
        yield ("历史模拟不代表未来收益。样本池固定，不能据此证明稳定超额收益。" if data["closed_windows"]
               else "研究日及之前尚无完整回测窗口。")
    elif name == "benchmark" and not data["studies"]:
        yield "研究日及之前尚无完整评测题组。"
    elif not data:
        yield "当前研究日未检索到匹配记录。"
