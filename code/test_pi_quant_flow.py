"""Test real web route -> real Pi -> real MCP -> calculation -> data-backed chart.

Only the upstream language model is scripted; no provider/key/network is used.
Set FINGRAPH_TEST_PI_RPC=1 once local Pi and MCP dependencies are installed.
"""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pi_chat import pi_chat_router
from pi_worker import PREFIX


DAY = "2026-12-11"
TARGET = "300308.SZ"
PEERS = ["300502.SZ", "002281.SZ"]


class ScriptedModel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        req = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.calls.append(req)
        n = len(self.server.calls)
        if n == 1:
            tool, args = "business_peers", {"symbol": TARGET, "as_of": DAY, "business": "transceiver", "limit": 12}
        elif n in (2, 4):
            tool, args = "live_forecast", {"as_of": DAY, "symbols": [TARGET], "business": "transceiver",
                                          "peers": PEERS if n == 2 else PEERS[:1]}
        elif n == 6:
            tool, args = "live_backtest", {"as_of": DAY, "symbols": ["688256.SH", "688041.SH"],
                                           "lookback": 60, "top_k": 1, "cost_bps": 10}
        elif n not in (3, 5, 7):
            self.send_error(400)
            return
        else:
            tool, args = "", {}
        if tool:
            delta = {"tool_calls": [{"id": f"call_{n}", "index": 0, "type": "function",
                                     "function": {"name": PREFIX + tool, "arguments": json.dumps(args)}}]}
        else:
            delta = {"content": "按本轮工具结果绘制。\n[[图表:" +
                     ("live_backtest" if n == 7 else "live_forecast") + "]]"}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part, finish in (({"role": "assistant"}, None), (delta, None), ({}, "tool_calls" if tool else "stop")):
            frame = {"id": f"completion-{n}", "object": "chat.completion.chunk", "created": 1, "model": "local-test",
                     "choices": [{"index": 0, "delta": part, "finish_reason": finish}]}
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


@unittest.skipUnless(os.getenv("FINGRAPH_TEST_PI_RPC") == "1", "requires installed Pi and GraphMCP")
class QuantFlow(unittest.TestCase):
    def test_peer_change_recalculates_graph_but_not_price_baseline(self):
        model = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedModel)
        model.calls = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LLM_PROVIDER="openai-compatible", LLM_MODEL="local-test",
                                     LLM_BASE_URL=f"http://127.0.0.1:{model.server_port}/v1",
                                     LLM_API_KEY="loopback-only", FINGRAPH_AS_OF=DAY,
                                     FINGRAPH_WEB_CHAT="1", FINGRAPH_OFFLINE="0",
                                     FINGRAPH_PI_USAGE_DB=str(Path(tmp) / "budget.sqlite"),
                                     FINGRAPH_CHAT_TEST_TOKEN_LIMIT="1000000"))
        app = FastAPI()
        router, close = pi_chat_router(Path(__file__).resolve().parents[1] / "data")
        app.include_router(router)
        app.router.add_event_handler("shutdown", close)
        client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 40000)))

        def send(question, session=None):
            request = {"as_of": DAY, "question": question}
            if session:
                request["session_id"] = session
            r = client.post("/api/research/pi-chat", json=request)
            self.assertEqual(r.status_code, 200, r.text)
            receipt = r.json()
            self.assertEqual(receipt["engine"], "pi")
            self.assertEqual(receipt["answer_blocks"][-1]["type"], "artifact", receipt)
            chart = receipt["artifacts"][receipt["answer_blocks"][-1]["artifact_index"]]
            self.assertEqual(chart["labels"], [f"T+{x}" for x in range(1, 6)])
            self.assertTrue(receipt["evidence"])
            self.assertTrue(all(row["available_at"] <= DAY for row in receipt["evidence"]))
            return receipt, {row["name"].split(" · ")[-1]: row["values"] for row in chart["series"]}

        first, lines1 = send("查中际旭创的光模块同行，以新易盛和光迅科技作参照，重算五日走势并画图。")
        self.assertEqual(first["tools"], [{"name": n, "ok": True} for n in ("business_peers", "live_forecast")])
        second, lines2 = send("同一个研究日，仅保留新易盛，再算一次并画图。", first["session_id"])
        self.assertEqual(second["session_id"], first["session_id"])
        self.assertEqual(second["tools"], [{"name": "live_forecast", "ok": True}])
        self.assertEqual(lines1["仅收盘价"], lines2["仅收盘价"])
        self.assertNotEqual(lines1["收盘价＋图谱"], lines2["收盘价＋图谱"])
        backtest = client.post("/api/research/pi-chat", json={"as_of": DAY, "session_id": second["session_id"],
            "question": "用寒武纪和海光信息回测过去60个交易日，每五日选一只、单边10个基点并画图。"})
        self.assertEqual(backtest.status_code, 200, backtest.text)
        payload = backtest.json()
        self.assertEqual(payload["tools"], [{"name": "live_backtest", "ok": True}])
        artifact = payload["artifacts"][payload["answer_blocks"][-1]["artifact_index"]]
        self.assertEqual(len(artifact["labels"]), 13)
        self.assertLessEqual(artifact["labels"][-1], DAY)
        self.assertTrue(all(len(row["values"]) == 13 for row in artifact["series"]))
        self.assertEqual({row["name"] for row in artifact["series"]}, {"收盘价＋图谱", "仅收盘价", "同池等权"})
        self.assertEqual(len(model.calls), 7)
