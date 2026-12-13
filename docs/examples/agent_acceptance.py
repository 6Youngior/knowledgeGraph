"""Exercise real read-only stdio tools on the course snapshot; never contact an LLM."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[2]
TARGET = "300308.SZ"
SUPPLIER = "300620.SZ"
LATEST = "2026-12-11"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


@asynccontextmanager
async def snapshot(day):
    """Each date gets its own process; no context is copied into a rewind."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(ROOT / "code/mcp_server.py"), "--as-of", day,
              "--data-dir", str(ROOT / "data")],
        env={"FINGRAPH_OFFLINE": "1", "FINGRAPH_WEB_RPC": "1", "FINGRAPH_PINNED_AS_OF": "1",
             "FINGRAPH_AS_OF": day, "FINGRAPH_WEB_SEARCH": "off"},
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool, **arguments):
            response = await session.call_tool(tool, {"as_of": day, **arguments})
            check(not response.isError,
                  f"{day} / {tool}: MCP 调用失败，检查代码、依赖和数据版本。")
            data = response.structuredContent
            # FastMCP puts plain dicts in a JSON text block, Pydantic models in both forms.
            if data is None and len(response.content) == 1 and response.content[0].type == "text":
                data = json.loads(response.content[0].text)
            check(isinstance(data, dict) and data.get("as_of") == day, f"{day} / {tool}: 研究日不一致。")
            return data

        yield call


async def supply(call, visible):
    chain = await call("industry_chain", symbol=TARGET, depth=1, since="2026-01-01",
                       include_low_confidence=False)
    rows = chain["direct"]
    check(all(r["day"] <= chain["as_of"] and r["confidence"] == "standard" for r in rows),
          "披露日或置信度筛选失效。")
    matches = [r for r in rows if r["source"] == SUPPLIER and r["target"] == TARGET
               and r["type"] == "SUPPLIES"]
    check(bool(matches) == visible, "光库科技 → 中际旭创的可见性异常。")
    if visible:
        check(any(r["day"] == "2026-08-18" and r["page"] == 19 and "1225477531" in r["url"]
                  and "中际旭创" in r["quote"] for r in matches), "未定位到原报告第 19 页。")
    else:
        check("1225477531" not in json.dumps(chain), "提前返回了报告地址。")
    return {"as_of": chain["as_of"], "supplier_hits": len(matches)}


async def disclosure(call, visible, require_pdf):
    progress = await call("search_industry_evidence", query="300502.SZ", relation="大规模放量")
    check(progress["status"] == ("matched" if visible else "not_found"),
          "新易盛 1.6T 进度未按可用日筛选。")
    if visible:
        row = progress["rows"][0]
        check(row["target"] == "1.6T 光模块" and row["available_at"] == "2026-11-19"
              and row["page"] == 1 and "1225678180" in row["url"], "产品、文件或页码不符。")
        detail = await call("read_industry_evidence", evidence_id=row["evidence_id"])
        check(detail["rows"] == [row], "证据编号回查与搜索结果不符。")
    result = {"as_of": progress["as_of"], "progress": progress["status"]}
    if require_pdf:
        pages = await call("search_disclosure_pages", symbol="300502.SZ",
                           query="回购 股数 成交总金额", document="1225678180.PDF")
        check(pages["status"] != "archive_unavailable", "请按文档建立四份公告的本地全文索引。")
        if visible:
            check(any(r["page"] == 2 and "4,216,253" in r["quote"]
                      and "799,863,809.47" in r["quote"] for r in pages["rows"]),
                  "公告原文未检出实际股数和成交金额。")
        else:
            check(pages["status"] == "no_visible_documents" and not pages["rows"],
                  "提前读到了公告正文。")
        result["full_text"] = pages["status"]
    return result


async def peer_comparison(call):
    company = "transceiver"
    selection = {"300502.SZ", "002281.SZ", SUPPLIER}
    result = await call("business_peers", symbol=TARGET, business=company, limit=12)
    check(result["status"] == "matched" and result.get("next_offset") is None,
          "同行检索不完整；请先核对快照版本或翻页。")
    matched = [r for r in result["peers"] if r["symbol"] in selection]
    codes = [r["symbol"] for r in matched]
    check(set(codes) == selection - {SUPPLIER}, "供需关系混入同行，或漏掉指定同行。")
    for row in matched:
        proof = next(r for r in row["shared"] if r["category_id"] == company)
        for key, symbol in (("target_evidence", TARGET), ("peer_evidence", row["symbol"])):
            doc = proof[key]
            check(doc["symbol"] == symbol and doc["available_at"] <= LATEST and doc["quote"]
                  and doc["page"] and doc["url"], "缺少双方研究日可见的业务依据。")

    forecasts = []
    for peers in (codes, [s for s in codes if s == "300502.SZ"]):
        data = await call("live_forecast", symbols=[TARGET], peers=peers, business=company)
        check(data["status"] == "ok" and data["computation"] == "on_demand"
              and data["price_as_of"] == LATEST, "没有在指定研究日现场计算。")
        row, = data["predictions"]
        check(row["symbol"] == TARGET and set(row["peers"]) == set(peers)
              and len(row["forecast_pct"]) == len(row["price_only_forecast_pct"]) == 5,
              "曲线或实际使用的同行不符。")
        forecasts.append((row, data["calculation_id"]))
    (a, first), (b, second) = forecasts
    check(first != second and a["forecast_pct"] != b["forecast_pct"]
          and a["price_only_forecast_pct"] == b["price_only_forecast_pct"],
          "本快照应出现不同的图谱计算结果及相同的收盘价基线。")
    invalid = await call("live_forecast", symbols=[TARGET], peers=[SUPPLIER], business=company)
    check(invalid["status"] == "unavailable" and not invalid.get("predictions"),
          "错误地使用供应商替代光模块同行。")
    return [{"peers": r["peers"], "graph_5d_pct": r["with_graph_5d_pct"],
             "close_only_5d_pct": r["price_only_5d_pct"], "calculation_id": cid} for r, cid in forecasts]


async def portfolio(call, k, **pool):
    data = await call("live_backtest", lookback=60, top_k=k, cost_bps=10, **pool)
    check(data["status"] == "ok" and data["price_as_of"] == LATEST and not data["windows_truncated"],
          "回测缺少行情或明细。")
    rules = data["rules"]
    check(rules["lookback"] == 60 and rules["top_k"] == k and rules["exposure"] == 0.95
          and rules["cost_bps"] == 10 and rules["min_cost_cny"] == 5
          and rules["business"] == pool.get("business", "")
          and set(rules["symbols"] or []) == set(pool.get("symbols", [])), "回测条件不符。")
    dates, windows = data["dates"], data["windows"]
    check(len(windows) == data["window_count"] == data["invested_windows"] == 12
          and len(dates) == 13 and dates[-1] == LATEST, "当前快照应有十二期完整交易。")
    for i, row in enumerate(windows):
        check(dates[i] == row["signal"] < row["entry"] < row["exit"] == dates[i + 1]
              and row["eligible"] > k, "窗口重叠、同日成交或交易池不足。")
        for mode in ("with_graph", "price_only"):
            picks = set(row[mode])
            check(len(picks) == len(row[mode]) == k and
                  (not rules["symbols"] or picks.issubset(rules["symbols"])), "入选标的异常。")
    summary = {"candidates": pool, "top_k": k, "calculation_id": data["calculation_id"]}
    for mode in ("with_graph", "price_only", "equal_weight"):
        row = data["results"][mode]
        orders = 2 * (sum(w["eligible"] for w in windows) if mode == "equal_weight" else k * len(windows))
        nav = row["nav"]
        check(row["orders"] == orders and row["cost_cny"] >= orders * rules["min_cost_cny"],
              "成交笔数或费用不符。")
        check(len(nav) == len(dates) and nav[0] == 1 and min(nav) > 0
              and abs((nav[-1] - 1) * 100 - row["net_return_pct"]) < 1e-6
              and abs((nav[-1] - 1) * rules["initial_cash_cny"] - row["net_change_cny"]) < 0.01,
              "净值、净收益率和盈亏不一致。")
        # Daily marks may have a deeper drawdown than the visible period endpoints.
        endpoint_dd = min((v / max(nav[:i + 1]) - 1) * 100 for i, v in enumerate(nav))
        check(-100 <= row["max_drawdown_pct"] <= endpoint_dd + 1e-6, "逐日回撤与期末净值冲突。")
        summary[mode] = {key: row[key] for key in ("net_return_pct", "max_drawdown_pct", "cost_cny")}
    return summary


async def run(require_pdf):
    report = {"scope": "stdio MCP only; no Pi or LLM", "supply_chain": [], "disclosures": [],
              "full_text_requested": require_pdf}
    for day in (LATEST, "2026-08-17"):
        async with snapshot(day) as call:
            report["supply_chain"].append(await supply(call, day == LATEST))
            if day == LATEST:
                report["forecasts"] = await peer_comparison(call)
                report["backtests"] = [
                    await portfolio(call, 1, symbols=["688256.SH", "688041.SH"]),
                    await portfolio(call, 2, business="transceiver"),
                ]
    for day in ("2026-11-19", "2026-11-18"):
        async with snapshot(day) as call:
            report["disclosures"].append(await disclosure(call, day == "2026-11-19", require_pdf))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-pdf", action="store_true", help="require the local disclosure page index")
    asyncio.run(run(parser.parse_args().with_pdf))
