"""Server session contract; worker doubles do not replace the Pi integration smoke."""
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pi_chat import pi_chat_router, package

DATA = Path(__file__).resolve().parents[1] / "data"
BASE = "http://127.0.0.1:8760"
PATH = "/api/research/pi-chat"
DAY = "2026-12-11"


class FakeWorker:
    active = True
    made = []

    @classmethod
    def status(cls):
        return {"available": cls.active, "reason": "model not configured"}

    def __init__(self, as_of, data_dir=None):
        self.as_of, self.data_dir = as_of, data_dir
        self.closed = False
        self.messages = []
        self.made.append(self)

    async def start(self):
        pass

    async def prompt(self, question):
        self.messages.append(question)
        yield {"type": "done", "text": "Pi 测试回答。"}

    async def close(self):
        self.closed = True


class PiWebTests(unittest.TestCase):
    def setUp(self):
        FakeWorker.active = True
        FakeWorker.made.clear()
        self.enterContext(patch.dict("os.environ", {"FINGRAPH_AS_OF": "2026-12-13"}))
        router, close = pi_chat_router(DATA, worker_type=FakeWorker)
        app = FastAPI()
        app.include_router(router)
        app.router.add_event_handler("shutdown", close)
        self.client = self.enterContext(TestClient(app, base_url=BASE, client=("127.0.0.1", 40000)))

    def test_agent_session_reuses_same_pi_with_same_cutoff(self):
        first = self.client.post(PATH, json={"as_of": DAY, "question": "最近表现如何？"})
        self.assertEqual(first.status_code, 200, first.text)
        receipt = first.json()
        self.assertEqual(receipt["engine"], "pi")
        key = receipt["session_id"]
        follow = self.client.post(PATH, json={"as_of": DAY, "question": "刚提到那只，和基线比呢？", "session_id": key})
        self.assertEqual(follow.json()["session_id"], key)
        self.assertEqual(len(FakeWorker.made), 1)
        self.assertEqual(len(FakeWorker.made[0].messages), 2)
        switch = self.client.post(PATH, json={"as_of": "2026-12-10", "question": "旧研究日", "session_id": key})
        self.assertEqual(switch.status_code, 409)
        self.assertEqual(switch.headers["x-fin-session"], "ended")
        new = self.client.post(PATH, json={"as_of": "2026-12-10", "question": "新的研究问题"})
        self.assertNotEqual(new.json()["session_id"], key)

    def test_transport_rejects_external_requests_invalid_date_and_client_rpc(self):
        req = {"as_of": DAY, "question": "你好"}
        for data in ({**req, "type": "bash"}, {**req, "question": "/web"},
                     {**req, "as_of": "2099-01-01"}):
            self.assertEqual(self.client.post(PATH, json=data).status_code, 422)
        self.assertEqual(self.client.post(PATH, json=req, headers={"origin": "https://elsewhere.example"}).status_code, 403)
        self.assertEqual(FakeWorker.made, [])

    def test_unconfigured_does_not_start_worker(self):
        FakeWorker.active = False
        r = self.client.get(PATH + "/status")
        self.assertFalse(r.json()["available"])
        self.assertEqual(r.json()["default_as_of"], DAY)
        assert r.json()["engine"] == "pi"
        self.assertEqual(self.client.post(PATH, json={"as_of": DAY, "question": "问一个研究问题"}).status_code, 503)
        self.assertFalse(FakeWorker.made)

    def test_only_requested_tool_artifacts_are_in_answer(self):
        result = {"as_of": DAY, "dates": ["2026-12-10", DAY], "lookback": 20, "source": "腾讯日线归档",
                  "stocks": [{"name": "寒武纪", "symbol": "688256.SH", "adjustment": "前复权",
                              "change_pct": [0, 0.8], "window_return_pct": None, "max_drawdown_pct": None}]}
        events = [{"type": "tool_end", "name": "historical_market_context", "ok": True, "data": result}]
        plain = package("收盘略有上行。", events, DAY, "key")
        self.assertTrue(plain["artifacts"])
        self.assertEqual(plain["answer_blocks"], [{"type": "markdown", "text": "收盘略有上行。"}])
        chart = package("先看走势。\n[[图表:historical_market_context]]", events, DAY, "key")
        self.assertEqual(chart["answer_blocks"][-1], {"type": "artifact", "artifact_index": 0})
        self.assertEqual(chart["artifacts"][0]["series"][0]["values"], [0, 0.8])
        future = package("没有可放的图。\n[[图表:historical_market_context]]", events, "2026-12-10", "key")
        self.assertFalse(future["artifacts"])
        self.assertEqual(len(future["answer_blocks"]), 1)

    def test_failure_signals_only_when_a_session_is_ended(self):
        from pi_worker import PiRateLimit

        established = self.client.post(PATH, json={"as_of": DAY, "question": "已开始。"})
        key = established.json()["session_id"]
        malformed = self.client.post(PATH, json={"as_of": DAY, "question": "/web", "session_id": key})
        self.assertNotIn("x-fin-session", malformed.headers)

        async def fail(worker, question):
            raise PiRateLimit("限流")
            yield  # async generator

        with patch.object(FakeWorker, "prompt", fail):
            failed = self.client.post(PATH, json={"as_of": DAY, "question": "继续。", "session_id": key})
        self.assertEqual(failed.status_code, 429)
        self.assertEqual(failed.headers["x-fin-session"], "ended")
        retry = self.client.post(PATH, json={"as_of": DAY, "question": "重试。", "session_id": key})
        self.assertEqual(retry.status_code, 409)

    def test_backtest_chart_is_net_return_and_does_not_place_future_data(self):
        data = {"as_of": DAY, "status": "ok", "dates": ["2026-12-04", DAY],
                "results": {"with_graph": {"nav": [1, 0.96]}, "price_only": {"nav": [1, 0.98]},
                            "equal_weight": {"nav": [1, 1.01]}}}
        event = {"type": "tool_end", "name": "live_backtest", "ok": True, "data": data}
        answer = "历史模拟。\n[[图表:live_backtest]]"
        rendered = package(answer, [event], DAY, "key")
        self.assertEqual(rendered["artifacts"][0]["series"][0]["values"], [0, -4])
        self.assertEqual(rendered["answer_blocks"][-1]["type"], "artifact")
        data["dates"][-1] = "2026-12-14"
        self.assertFalse(package(answer, [event], DAY, "key")["artifacts"])

    def test_live_forecast_uses_latest_successful_parameters_and_real_paths(self):
        start = {"as_of": DAY, "price_as_of": DAY, "status": "ok"}
        def call(values, *, ok=True, **changes):
            return {"type": "tool_end", "name": "live_forecast", "ok": ok,
                    "data": {**start, **changes, "predictions": [{
                        "name": "目标", "price_only_forecast_pct": [0, 1, 2, 3, 4],
                        "forecast_pct": values,
                    }]}}
        text = "本次重算。\n[[图表:live_forecast]]"
        old, latest = call([1]*5), call([2]*5)
        got = package(text, [old, latest], DAY, "key")
        idx = got["answer_blocks"][-1]["artifact_index"]
        self.assertEqual(got["artifacts"][idx]["series"][1]["values"], [2]*5)
        self.assertIn("收盘价＋图谱", got["artifacts"][idx]["series"][1]["name"])
        for invalid in (call([2]*5, ok=False), call([2]*5, price_as_of="2026-12-12"),
                        call([2]*5, status="unavailable")):
            got = package(text, [old, invalid], DAY, "key")
            self.assertEqual(got["answer_blocks"], [{"type": "markdown", "text": "本次重算。"}])


if __name__ == "__main__":
    unittest.main()
