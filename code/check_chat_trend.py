"""Real browser → Pi RPC → GraphMCP → chart, with a loopback model fixture.

With site dependencies, Playwright and Chromium installed, run:
    python code/check_chat_trend.py
The actual Pi and project MCP subprocesses run. Only the model is scripted. Both HTTP servers are on
loopback. No .env, provider credentials, screenshots or production usage DB.
"""
import argparse
import json
import os
from fastapi.responses import StreamingResponse
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DAY, EMPTY = "2026-12-11", "2010-01-04"
SYMBOL = "688256.SH"
INTRO = "寒武纪做什么业务？简短回答。"
FOLLOW = "它最近 20 个交易日走势如何？请画图。"
MISSING = "画出寒武纪最近 20 个交易日的走势。"


@contextmanager
def serve(application):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(application, log_level="error", lifespan="on"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Loopback server did not start")
                time.sleep(.02)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=18)


def message_text(value):
    if isinstance(value, list):
        return "".join(x.get("text", "") for x in value if isinstance(x, dict))
    return value or ""


def provider():
    stub = FastAPI()

    @stub.post("/v1/chat/completions")
    def complete(body: dict):
        from pi_worker import TOOLS
        messages = body["messages"]
        user_texts = [message_text(m["content"]) for m in messages if m["role"] == "user"]
        user = user_texts[-1]
        assert user in (INTRO, FOLLOW, MISSING)
        if user == FOLLOW:
            assert user_texts == [INTRO, FOLLOW]
        else:
            assert user_texts == [user]
        if messages[-1]["role"] == "user":
            day = EMPTY if user == MISSING else DAY
            assert day in message_text(messages[0]["content"])
            graph = user == INTRO
            name = "historical_business_context" if graph else "historical_market_context"
            assert {t["function"]["name"] for t in body["tools"]} == {"mcp__fingraph__" + name for name in TOOLS}
            args = {"symbols": [SYMBOL], "as_of": day}
            if not graph:
                args["lookback"] = 20
            answer = {"tool_calls": [{
                "index": 0, "id": "test-" + ("graph" if graph else "market"),
                "type": "function", "function": {"name": "mcp__fingraph__" + name, "arguments": json.dumps(args)},
            }]}
        else:
            assert messages[-1]["role"] == "tool"
            result = json.loads(message_text(messages[-1]["content"]))
            if user == INTRO:
                row = result["relationships"][0]
                assert row["symbol"] == SYMBOL and row["evidence"]["page"]
                text = row["company"] + "的业务包括" + row["business"] + "。"
            elif user == FOLLOW:
                series = result["stocks"][0]
                assert series["symbol"] == SYMBOL and result["price_as_of"] == DAY
                text = (f"寒武纪区间涨跌 {series['window_return_pct']:+.2f}%。\n[[图表:historical_market_context]]\n"
                        f"行情截至 {result['price_as_of']}。")
            else:
                assert result["status"] == "unavailable"
                text = "不应显示的测试文字。\n[[图表:historical_market_context]]"
            answer = {"content": text}

        def events():
            for delta, finish in (({"role": "assistant"}, None), (answer, None),
                                  ({}, "tool_calls" if "tool_calls" in answer else "stop")):
                item = {"id": "chatcmpl-local-test", "object": "chat.completion.chunk", "created": 1,
                        "model": "local-protocol-check",
                        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                if finish:
                    item["usage"] = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
                yield "data: " + json.dumps(item) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream")
    return stub


def expected():
    # Independent cross-check of the raw archived Tencent prices.
    archive = json.loads((ROOT / "data/rotation.json").read_bytes())
    prices = {d: p for d, p in archive["series"][SYMBOL]["closes"] if d <= DAY}
    days = sorted(prices)[-21:]
    assert len(days) == 21 and days[-1] == DAY
    changes = [round((prices[d] / prices[days[0]] - 1) * 100, 6) for d in days]
    return days, changes


def check(browser, base, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce",
                            locale="zh-CN", service_workers="block")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def local_only(route):
        url = route.request.url
        if not url.startswith(base + "/") or "/api/research/chat" in url:
            errors.append(url)
            return route.abort()
        route.continue_()

    page.route("**/*", local_only)
    get = page.locator
    page.goto(base + "/chat")
    expect(get("#chat-question")).to_be_enabled()

    def ask(text, status=200):
        get("#chat-question").fill(text)
        with page.expect_response(base + "/api/research/pi-chat", timeout=60000) as event:
            get("#chat-send").click()
        response = event.value
        assert response.status == status, (response.status, response.text()[:200])
        return response.request.post_data_json, response.json()

    get("#chat-mode").select_option("research")
    get("#chat-as-of").fill(DAY)
    _, first = ask(INTRO)
    assert first["engine"] == "pi" and first["evidence"] and first["tools"] == [{"name": "historical_business_context", "ok": True}]
    expect(get(".assistant")).to_contain_text(first["answer"])
    expect(get(".assistant .agent-answer .artifact,.assistant .agent-answer a")).to_have_count(0)
    trace = get(".assistant .research-tools")
    expect(trace.locator("ol")).to_be_hidden()
    trace.locator("summary").click()
    expect(trace.locator("li")).to_contain_text("业务与同行 · 完成")
    trace.locator("button").click()
    expect(get("#tool-folio .source-book a").first).to_be_visible()
    get("#tool-folio .back-to-case").click()
    trace.locator("summary").click()
    expect(get("#tool-folio")).to_be_hidden()

    request, second = ask(FOLLOW)
    assert request["session_id"] == first["session_id"] == second["session_id"]
    assert second["tools"] == [{"name": "historical_market_context", "ok": True}]
    blocks = second["answer_blocks"]
    assert [b["type"] for b in blocks] == ["markdown", "artifact", "markdown"]
    chart = second["artifacts"][blocks[1]["artifact_index"]]
    days, changes = expected()
    assert chart["type"] == "line" and chart["labels"] == days
    assert chart["series"] == [{"name": "寒武纪", "values": changes}]
    answer = get(".assistant").last.locator(".agent-answer")
    expect(answer).to_contain_text(f"{changes[-1]:+.2f}%")
    curve = answer.locator(".ink-chart svg path[stroke]")
    expect(curve).to_have_count(1)
    assert curve.get_attribute("d").count("L") == len(days) - 1
    expect(answer.locator(".ink-chart svg")).to_be_visible()
    expect(get("#tool-folio")).to_be_hidden()
    axis=answer.locator(".axis-label")
    labels=axis.evaluate_all("""ticks=>ticks.map(node=>{
        const {left,right}=node.getBoundingClientRect();
        return {left,right,label:node.textContent};
    })""")
    assert len(labels)>=2 and labels[0]["label"]==days[0][5:] and labels[-1]["label"]==days[-1][5:]
    assert all(a["right"]+6<=b["left"] for a,b in zip(labels,labels[1:])), labels
    # Compact ticks do not replace full dates or remove any samples.
    chart_ui=answer.locator(".ink-chart")
    chart_ui.press("Home")
    expect(answer.locator(".ink-cursor")).to_have_text(days[0])
    expect(answer.locator(".ink-value")).to_have_text("0.00%")
    chart_ui.press("ArrowRight")
    expect(answer.locator(".ink-cursor")).to_have_text(days[1])
    expect(answer.locator(".ink-value")).to_have_text(f"{changes[1]:.2f}%")
    chart_ui.press("End")
    expect(answer.locator(".ink-cursor")).to_have_text(days[-1])
    expect(answer.locator(".ink-value")).to_have_text(f"{changes[-1]:.2f}%")
    answer.locator(".chart-data summary").click()
    rows = answer.locator(".chart-data tbody tr").evaluate_all(
        "rows => rows.map(r => [r.cells[0].innerText, Number(r.cells[1].innerText)])")
    assert rows == [[day, value] for day, value in zip(days, changes)]
    assert page.evaluate("""() => [...document.querySelectorAll(
      'html,.agent-answer,.ink-chart,#chat-form')].every(e => e.scrollWidth <= e.clientWidth + 1)""")

    get("#chat-as-of").fill(EMPTY)
    expect(get(".assistant")).to_have_count(0)
    request, failed = ask(MISSING, 422)
    assert not request.get("session_id")
    partial = failed["partial"]
    assert "session_id" not in partial and "answer" not in partial and not partial["artifacts"]
    assert partial["tool_details"][0]["status"] == "unavailable"
    expect(get(".failure")).to_have_count(1)
    expect(get(".failure .research-tools summary")).to_contain_text("历史行情 · 数据不足")
    expect(get(".failure")).to_contain_text("当前研究日没有查到可核验结果")
    expect(get("#chat-transcript")).not_to_contain_text("不应显示的测试文字")
    expect(get(".assistant,#chat-transcript .artifact")).to_have_count(0)
    expect(get("#chat-question")).to_have_value(MISSING)
    # A disabled provider must expose setup instead of an ersatz local chat.
    os.environ["FINGRAPH_WEB_CHAT"] = "0"
    try:
        page.reload()
        expect(get("#chat-setup")).to_be_visible()
        expect(get("#chat-question")).to_be_editable()
        expect(get("#chat-send")).to_be_disabled()
        expect(get("#chat-transcript > article")).to_have_count(0)
    finally:
        os.environ["FINGRAPH_WEB_CHAT"] = "1"
    assert not errors, errors
    page.close()
    print(f"PASS {width}×{height} controlled provider: plain → {days[0]}…{days[-1]} "
          f"({changes[-1]:+.2f}%, 21 dated close points) → no data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", help="Path to Chromium; defaults to Playwright Chromium")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled.")

    with TemporaryDirectory() as tmp, serve(provider()) as endpoint:
        os.environ.update(LLM_BASE_URL=endpoint + "/v1", LLM_API_KEY="unused-test-value",
                          LLM_MODEL="local-protocol-check", LLM_PROVIDER="openai-compatible", FINGRAPH_WEB_CHAT="1",
                          FINGRAPH_PI_USAGE_DB=str(Path(tmp) / "test.sqlite"),
                          FINGRAPH_AS_OF="2026-12-11", FINGRAPH_OFFLINE="0", FINGRAPH_CHAT_TEST_TOKEN_LIMIT="1000000")
        with patch("dotenv.load_dotenv", return_value=False):
            from app import app
        with serve(app) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=args.executable)
            for width, height in ((1440, 900), (390, 844), (320, 640)):
                check(browser, base, width, height)
            browser.close()


if __name__ == "__main__":
    main()
