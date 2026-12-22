"""Transport checks. Set FINGRAPH_TEST_PI_RPC=1 for real Pi + GraphMCP on loopback.

The optional test scripts only the upstream SSE provider. It does not read .env
or contact a real model. Requires the pinned Node and MCP dependencies.
"""
import asyncio
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pi_worker import PREFIX, TOOLS, PiError, PiWorker, _data, validate_prompt


DAY = "2026-10-12"
TOOL = PREFIX + "historical_market_context"


class WorkerValidation(unittest.TestCase):
    def test_no_terminal_commands(self):
        for message in ["", "  /web", "\t/usage", "!command", "\0", {"type": "bash"}]:
            with self.subTest(message=message), self.assertRaises(PiError):
                validate_prompt(message)
        self.assertEqual(validate_prompt("寒武纪 / 海光信息"), "寒武纪 / 海光信息")

    def test_pinned_ceiling(self):
        with patch.dict(os.environ, FINGRAPH_AS_OF=DAY):
            for date in ("2026-10-13", "2026-02-30", "20261012", "latest"):
                with self.assertRaises(PiError):
                    PiWorker(date)

    def test_only_successful_typed_results(self):
        for text in ('{"price":NaN}', 'null', 'not a tool result', '{"price":1e999}'):
            self.assertIsNone(_data({"isError": False, "result": {"content": [{"type": "text", "text": text}]}}))
        result = {"content": [{"type": "text", "text": '{"value": 4}'}]}
        self.assertIsNone(_data({"isError": True, "result": result}))
        self.assertEqual(_data({"isError": False, "result": result}), {"value": 4})


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.calls.append(body)
        n = len(self.server.calls)
        if self.path != "/v1/chat/completions" or n > 5:
            self.send_error(400)
            return
        if n == 5:
            self.server.waiting.set()
            self.server.release.wait(10)
            return
        if n in (1, 3):
            args = {"symbols": ["688256.SH"], "lookback": 20,
                    "as_of": DAY if n == 1 else "2026-11-02"}
            delta = {"tool_calls": [{"id": f"call_{n}", "index": 0, "type": "function",
                                      "function": {"name": TOOL, "arguments": json.dumps(args)}}]}
        else:
            delta = {"content": "行情核对。\n[[图表:historical_market_context]]" if n == 2 else "无可用数据。"}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        reason = "tool_calls" if "tool_calls" in delta else "stop"
        for part, finish in (({"role": "assistant"}, None), (delta, None), ({}, reason)):
            frame = {"id": f"completion-{n}", "object": "chat.completion.chunk", "created": 1,
                     "model": "local-test", "choices": [{"index": 0, "delta": part, "finish_reason": finish}]}
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


@unittest.skipUnless(os.getenv("FINGRAPH_TEST_PI_RPC") == "1", "requires installed Pi and GraphMCP")
class RealPi(unittest.IsolatedAsyncioTestCase):
    async def test_session(self):
        stub = ThreadingHTTPServer(("127.0.0.1", 0), Loopback)
        stub.calls = []
        stub.waiting, stub.release = threading.Event(), threading.Event()
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        self.addCleanup(stub.server_close)
        self.addAsyncCleanup(asyncio.to_thread, stub.shutdown)
        self.addCleanup(stub.release.set)
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "budget.sqlite"
            with patch.dict(os.environ, LLM_PROVIDER="openai-compatible", LLM_MODEL="local-test",
                            LLM_BASE_URL=f"http://127.0.0.1:{stub.server_port}/v1",
                            LLM_API_KEY="loopback-only", FINGRAPH_AS_OF=DAY,
                            FINGRAPH_WEB_CHAT="1", FINGRAPH_OFFLINE="0",
                            FINGRAPH_PI_USAGE_DB=str(ledger), FINGRAPH_CHAT_TEST_TOKEN_LIMIT="1000000"):
                worker = PiWorker(DAY)
                try:
                    await worker.start()
                    directory = Path(worker._tmp.name)
                    proc = worker._proc
                    for text, ok in (("寒武纪近期走势？", True), ("再看下月。", False)):
                        events = [event async for event in worker.prompt(text)]
                        self.assertEqual([e["type"] for e in events],
                                         ["tool_start", "tool_end", "text_delta", "done"])
                        self.assertEqual(events[0]["id"], events[1]["id"])
                        self.assertEqual(events[1]["ok"], ok)
                        if ok:
                            self.assertEqual(events[1]["data"]["dates"][-1], DAY)
                            self.assertEqual(len(events[1]["data"]["dates"]), 21)
                            self.assertIn("[[图表:historical_market_context]]", events[-1]["text"])
                        else:
                            self.assertIsNone(events[1]["data"])
                    self.assertEqual(len(stub.calls), 4)
                    for call in stub.calls:
                        self.assertEqual({t["function"]["name"] for t in call["tools"]},
                                         {PREFIX + t for t in TOOLS})
                        self.assertIn(DAY, call["messages"][0]["content"])
                    self.assertEqual([m["role"] for m in stub.calls[2]["messages"]],
                                     ["system", "user", "assistant", "tool", "assistant", "user"])
                    self.assertTrue(ledger.is_file())

                    async def pending():
                        async for _ in worker.prompt("继续。"):
                            pass
                    task = asyncio.create_task(pending())
                    self.assertTrue(await asyncio.to_thread(stub.waiting.wait, 8))
                    with self.assertRaises(PiError):
                        await anext(worker.prompt("同时提问。"))
                    await asyncio.wait_for(worker.abort(), 12)
                    with self.assertRaises(PiError):
                        await task
                    self.assertTrue(worker.closed)
                    self.assertIsNotNone(proc.returncode)
                    self.assertFalse(directory.exists())
                finally:
                    await worker.close()
            db = sqlite3.connect(ledger)
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM llm_requests").fetchone()[0], 5)
            finally:
                db.close()
