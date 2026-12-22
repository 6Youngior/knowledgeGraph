"""Exercise /chat -> real Pi/GraphMCP -> loopback Chat Completions (never a paid API).

python code/check_chat_native_limits.py [--executable /path/to/chromium] [--slow]
--slow keeps a single healthy turn open past the former Python AND browser deadlines.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from playwright.sync_api import expect, sync_playwright
from check_chat_trend import DAY, serve

LONG = "绝不省略开头。" + " hello" * 6000 + " 【已到长答末尾】"
PART = "【截断测试】这是服务商已返回的正文，不能丢。"
FOLLOW = "请从刚才中断的地方继续回答，不要重复已有内容。"
AGAIN = "【续答成功】"
NO_TEXT = "本题测试只有结束标志而没有正文。"
SLOW = "本题测试长时间运行。"
COMPLEX = "请按同一研究日逐项查证并给出完整回答。"
OUTLINE = "为知识图谱课程简单介绍一下这个工具。"


def upstream(*, slow):
    provider = FastAPI()
    seen = []
    @provider.post("/v1/chat/completions")
    async def completions(req: Request):
        body = await req.json()
        assert not ({"max_tokens", "max_completion_tokens"} & body.keys()), "project injected an output cap"
        content = next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user")
        user = (content if isinstance(content, str) else
                "".join(x["text"] for x in content if x["type"] == "text"))
        # Count actual HTTP requests, not tool calls inferred from the UI.
        same = sum(item == user for item in seen)
        seen.append(user)
        reason, delay = "stop", False
        if user == COMPLEX and same < 7:
            name = "mcp__fingraph__overview"
            assert any(t["function"]["name"] == name for t in body["tools"])
            delta = {"tool_calls":[{"index":0,"id":f"tool-{same}","type":"function",
                                    "function":{"name":name,"arguments":"{}"}}]}
            reason = "tool_calls"
        elif user == COMPLEX:
            delta = {"content":LONG}
        elif user == OUTLINE:
            delta, reason = {"content":PART}, "length"
        elif user == NO_TEXT:
            delta, reason = {}, "length"
        elif user == FOLLOW and any(PART in str(m.get("content")) for m in body["messages"] if m["role"]=="assistant"):
            delta = {"content":AGAIN}
        elif user == SLOW and slow:
            delta, delay = {"content":"长轮次正常结束。"}, True
        else:
            delta = {"content":"正常短答。"}

        async def events():
            def frame(part, finish=None):
                item={"id":"fixture","object":"chat.completion.chunk","created":1,"model":"loopback-check",
                      "choices":[{"index":0,"delta":part,"finish_reason":finish}]}
                if finish: item["usage"]={"prompt_tokens":11,"completion_tokens":6004 if user==COMPLEX and finish=="stop" else 4}
                return "data: " + json.dumps(item) + "\n\n"
            yield frame({"role":"assistant"})
            if delay:
                # Real time and genuine progress, not a mock clock or provider hang.
                for _ in range(19):
                    await asyncio.sleep(10)
                    yield frame({"content":"."})
            yield frame(delta)
            yield frame({},reason)
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(),media_type="text/event-stream")
    return provider, seen


def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--executable")
    arg.add_argument("--slow",action="store_true")
    options=arg.parse_args()
    provider, seen=upstream(slow=options.slow)
    with TemporaryDirectory() as tmp, serve(provider) as endpoint:
        ledger=Path(tmp)/"must-not-open.sqlite"
        # Deliberately simulate an old .env that imposed 1024 plus a depleted shared budget.
        settings=dict(LLM_BASE_URL=endpoint+"/v1", LLM_API_KEY="local-fixture-not-a-key",
                      LLM_MODEL="loopback-check", LLM_PROVIDER="openai-compatible", FINGRAPH_WEB_CHAT="1",
                      FINGRAPH_AS_OF=DAY, FINGRAPH_OFFLINE="0", FINGRAPH_MODEL_MAX_OUTPUT_TOKENS="",
                      FINGRAPH_MODEL_CONTEXT_WINDOW="", FINGRAPH_CHAT_TEST_TOKEN_LIMIT="", FINGRAPH_WEB_MODELS="",
                      LLM_MAX_OUTPUT_TOKENS="1024", FINGRAPH_LLM_TEST_TOKEN_LIMIT="1", FINGRAPH_PI_USAGE_DB=str(ledger))
        with patch.dict(os.environ,settings), patch("dotenv.load_dotenv",return_value=False):
            from app import app
            with serve(app) as base, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=options.executable)
                page=browser.new_page(locale="zh-CN",service_workers="block")
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base+"/") else route.abort())
                page.goto(base+"/chat")
                get=page.locator
                expect(get("#chat-question")).to_be_enabled()
                get("#chat-mode").select_option("research")
                get("#chat-as-of").fill(DAY)
                def ask(q, timeout=90000):
                    get("#chat-question").fill(q)
                    with page.expect_response(base+"/api/research/pi-chat",timeout=timeout) as item:
                        get("#chat-send").click()
                    res=item.value
                    assert res.status==200,(res.status,res.text()[:400])
                    expect(get("#chat-send")).to_be_disabled()  # blank composer
                    return res.json()

                result=ask(COMPLEX)
                sid=result["session_id"]
                assert seen.count(COMPLEX)==8
                assert result["answer"]==LONG and len(result["tools"])==7 and all(t["ok"] for t in result["tools"])
                expect(get(".assistant").last).to_contain_text("【已到长答末尾】")
                print(f"PASS: 7 real MCP calls, 8 model HTTP requests, {len(COMPLEX)} input / {len(LONG)} visible output characters",flush=True)
                cut=ask(OUTLINE)
                assert cut["finish_reason"]=="length" and cut["answer"]==PART and cut["session_id"]==sid
                last=get(".assistant").last
                expect(last).to_contain_text(PART)
                expect(last).to_contain_text("服务端输出上限")
                resumed=ask(FOLLOW)
                assert resumed["session_id"]==sid and resumed["answer"]==AGAIN
                print("PASS: upstream length preserves verified partial text; same-session follow-up received the real prior assistant turn",flush=True)
                empty=ask(NO_TEXT)
                assert empty["finish_reason"]=="length" and empty["answer"]=="" and empty["session_id"]==sid
                expect(get(".assistant").last).to_contain_text("未产生可显示的正文")
                # Session no longer expires on the former 24th user turn.
                for i in range(23):
                    out=ask(f"普通短问题 {i}")
                    assert out["answer"]=="正常短答。" and out["session_id"]==sid
                assert not ledger.exists()
                print("PASS: no fabricated text or lost session; 27 turns, including normal short answers; legacy budget 1 ignored, no ledger created",flush=True)
                if options.slow:
                    out=ask(SLOW,timeout=240000)
                    assert out["session_id"]==sid and "长轮次正常结束" in out["answer"]
                    print("PASS: browser completed a >190-second turn in the same session",flush=True)
                browser.close()

if __name__=="__main__":
    main()
