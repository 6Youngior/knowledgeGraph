"""Three-turn browser API acceptance check. Offline unless --live-model is explicitly set."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI

from research_chat import MAX_STEPS, chat_router

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-10-19"
PATH = "/api/research/chat"
PAIR = ["300499.SZ", "603019.SH"]
QUESTIONS = [
    "高澜股份和中科曙光未来五个交易日哪家预测更强？比较图谱和仅量价的预测，并附两家财报证据。",
    "第一家最近披露的营业收入是多少？请注明原文页码。",
    "把刚才比较的两家公司的最近营业收入画成一张柱状图，标明报告期。",
]


class CheckFailed(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def scripted_provider(request):
    """Replace only the remote model, not the router, history, data, charts or budget checks."""
    require(request.url.host == "provider.invalid", "离线测试只允许模拟接口")
    body = json.loads(request.content)
    messages = body["messages"]
    turn = sum(m["role"] == "user" for m in messages)
    if messages[-1]["role"] == "user":
        name = "compare_forecast" if turn == 1 else "filing_metrics"
        args = {"stocks": PAIR[:1] if turn == 2 else PAIR}
        call = {"type": "function", "id": f"check_{turn}",
                "function": {"name": name, "arguments": json.dumps(args)}}
        message = {"role": "assistant", "tool_calls": [call]}
    else:
        require(messages[-1]["role"] == "tool", "未收到工具输出")
        message = {"role": "assistant", "content": "离线模拟回复，仅检查工具和界面数据。"}
    return httpx.Response(200, json={"choices": [{"message": message}], "usage": {"total_tokens": 1}})


def verify(turn, result):
    require(result["as_of"] == DAY and result["answer"].strip(), "研究日不一致或缺少回答")
    tools = [t["name"] for t in result["tools"] if t["ok"]]
    expected = "compare_forecast" if turn == 1 else "filing_metrics"
    require(expected in tools, f"未成功调用 {expected}")
    evidence = result["evidence"]
    require(all(r["available_at"] <= DAY for r in evidence), "出现研究日之后的证据")
    pages = {(r["symbol"], r["page"]) for r in evidence if r["url"].startswith("https://")}
    views = result["artifacts"]
    require(views and all(v["as_of"] == DAY for v in views), "图表研究日不匹配")
    if turn == 1:
        require({(PAIR[0], 11), (PAIR[1], 8)} <= pages, "缺少两家公司的业务原文页")
        require(result["research_context"]["stocks"] == PAIR, "对比顺序未保留")
        require(any(v["type"] == "bar" and len(v["series"]) == 2 for v in views), "缺少双模型预测图")
    elif turn == 2:
        require((PAIR[0], 58) in pages, "缺少第一家中报营收原页")
        require(any(r.get("amount_cny") == "493606783.96" for v in views for r in v.get("rows", [])),
                "未核实第一家企业最新可见营收")
        require(result["research_context"].get("comparison") == PAIR, "聚焦单家公司后丢失原对比组")
    else:
        require({(PAIR[0], 58), (PAIR[1], 39)} <= pages, "缺少两家公司营收出处")
        require(any(v["type"] == "bar" and v.get("unit") == "亿元"
                    and sorted(v["series"][0]["values"]) == [4.936068, 74.658102] for v in views),
                "未生成正确的两家公司营收对比图")
    print(f"{turn}/3  {', '.join(tools)}  |  {len(evidence)} 条原文  |  {len(views)} 份图表")


async def run(transport, budget_path):
    app = FastAPI()
    app.include_router(chat_router(ROOT / "data", transport=transport, budget_path=budget_path))
    local = httpx.ASGITransport(app=app, client=("127.0.0.1", 8181))
    async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=local, trust_env=False) as client:
        status = (await client.get(PATH + "/status")).json()
        require(status["available"], status["reason"])
        body = {"as_of": DAY, "messages": []}
        for turn, question in enumerate(QUESTIONS, start=1):
            body["messages"].append({"role": "user", "content": question})
            resp = await client.post(PATH, json=body)
            data = resp.json()
            if not resp.is_success:
                reason = data.get("detail")
                raise CheckFailed(f"第 {turn} 轮 HTTP {resp.status_code}：" +
                                  (reason if isinstance(reason, str) else "请求不符合对话约束"))
            verify(turn, data)
            body["messages"].append({"role": "assistant", "content": data["answer"][:5900]})
            body["research_context"] = data["research_context"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live-model", action="store_true",
                        help="使用项目已配置的模型和共享项目预算；会外发三轮问题与工具资料并可能产生费用。")
    args = parser.parse_args(argv)
    try:
        if args.live_model:
            print(f"真实模型模式：最多 {len(QUESTIONS) * MAX_STEPS} 次模型请求，可能计费。", flush=True)
            load_dotenv(ROOT / ".env")
            asyncio.run(run(None, None))
        else:
            print("离线验收：固定工具选择，本地真实档案，不调用外部模型。")
            config = {"LLM_BASE_URL": "https://provider.invalid/v1", "LLM_API_KEY": "offline-fixture",
                      "LLM_MODEL": "fixture", "LLM_MAX_OUTPUT_TOKENS": "1024", "FINGRAPH_WEB_CHAT": "1", "FINGRAPH_OFFLINE": "0",
                      "FINGRAPH_AS_OF": DAY, "FINGRAPH_LLM_TEST_TOKEN_LIMIT": "1000000"}
            with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, config):
                budget = Path(folder) / "check.sqlite"
                sizes = []

                def measure(request):
                    sizes.append(len(request.content))
                    return scripted_provider(request)

                asyncio.run(run(httpx.MockTransport(measure), budget))
                # The ledger retains the original reservation even after mock usage settles.
                with closing(sqlite3.connect(budget)) as db:
                    peak = db.execute("SELECT MAX(reserved_tokens) FROM llm_requests").fetchone()[0]
                print(f"离线模拟 {len(sizes)} 次模型请求，按顺序的请求体字节数：{', '.join(map(str, sizes))}。"
                      f"单次最高预算预留 {peak}，不是实际 token 用量。")
    except CheckFailed as exc:
        print(f"未通过：{exc}")
        return 1
    except Exception as exc:
        print(f"未通过：{type(exc).__name__}。请检查依赖和本地档案。")
        return 1
    print("通过：本例模型选工具、上下文及图表核验；未评分回答文字。" if args.live_model else
          "通过：多轮上下文、归档工具与图表核验；未验证真实模型选工具或回答质量。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
