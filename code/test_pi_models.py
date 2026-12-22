"""Configured model catalog and session scope. No real provider or user key."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pi_chat import pi_chat_router
import pi_worker
from test_pi_chat import BASE, DATA, DAY, PATH, FakeWorker


CONFIG = ("node", "python", "openai-compatible", "local-test", "loopback-only",
          "http://127.0.0.1:8133/v1", 1024, 32768)


class CatalogWorker(FakeWorker):
    status = staticmethod(pi_worker.PiWorker.status)

    def __init__(self, *args, model_selector, **kwargs):
        super().__init__(*args, **kwargs)
        self.selector = model_selector


def client(case, worker):
    app = FastAPI()
    router, close = pi_chat_router(DATA, worker_type=worker)
    app.include_router(router)
    app.router.add_event_handler("shutdown", close)
    return case.enterContext(TestClient(app, base_url=BASE, client=("127.0.0.1", 40000)))


class ModelSelection(unittest.TestCase):
    def setUp(self):
        CatalogWorker.made.clear()
        self.enterContext(patch.dict(os.environ, FINGRAPH_AS_OF=DAY,
                                     FINGRAPH_WEB_MODELS=" local-test, another/target, another/target, "))
        self.enterContext(patch.object(pi_worker, "_config", return_value=CONFIG))
        self.web = client(self, CatalogWorker)
        self.status = self.web.get(PATH + "/status").json()
        self.default, self.other = self.status["models"]

    def test_catalog_and_isolated_launch(self):
        for secret in (CONFIG[4], CONFIG[5]):
            self.assertNotIn(secret, json.dumps(self.status))
        self.assertEqual([self.default["label"], self.other["label"]], ["local-test", "another/target"])
        with tempfile.TemporaryDirectory() as tmp:
            cmd, env = pi_worker._launch(tmp, DAY, DATA, model_selector=self.other["selector"])
            self.assertEqual(env["LLM_MODEL"], "another/target")
            self.assertEqual(cmd[cmd.index("--model")+1], "openai-compatible/another/target")
            self.assertEqual(env["FINGRAPH_WEB_SEARCH"], "off")
            self.assertNotIn("FINGRAPH_WEB_MODELS", env)
            with self.assertRaises(pi_worker.PiError):
                pi_worker._launch(tmp, DAY, DATA, model_selector="b"*20)
        with patch.dict(os.environ, FINGRAPH_WEB_MODELS="another/target,local-test"):
            self.assertEqual(self.status["models"], CatalogWorker.status()["models"])

    def test_invalid_server_config_fails_closed(self):
        for value in ("--other", "https://invalid.test", CONFIG[4], "sk-no-secret"):
            with self.subTest(value=value), patch.dict(os.environ, FINGRAPH_WEB_MODELS=value):
                result = CatalogWorker.status()
                self.assertFalse(result["available"])
                self.assertNotIn(value, json.dumps(result))
                self.assertNotIn("models", result)

    def test_reject_unconfigured_model_and_wrong_date_before_launch(self):
        req = {"as_of": DAY, "question": "哪些公司值得比较？"}
        for extra in ({"model_selector": "another/target"}, {"model": "local-test"},
                      {"provider": "opencode-go"}, {"base_url": "http://other"}, {"mode": "web"}):
            self.assertEqual(self.web.post(PATH, json=req | extra).status_code, 422)
        for extra in ({"model_selector": "a"*20}, {"mode": "latest", "as_of": "2026-01-02"}):
            self.assertEqual(self.web.post(PATH, json=req | extra).status_code, 409)
        self.assertFalse(CatalogWorker.made)

    def test_pin_real_model_and_mode_even_when_dates_coincide(self):
        req = {"as_of": DAY, "question": "你好", "model_selector": self.other["selector"], "mode": "latest"}
        packet = self.web.post(PATH, json=req).json()
        self.assertEqual(packet["model_label"], self.other["label"])
        self.assertEqual(packet["mode"], "latest")
        self.assertEqual(CatalogWorker.made[0].selector, self.other["selector"])
        follow = {**req, "session_id": packet["session_id"]}
        for extra in ({"model_selector": None}, {"model_selector": self.default["selector"]}, {"mode": "research"}):
            rejected = self.web.post(PATH, json=follow | extra)
            self.assertEqual(rejected.status_code, 409)
            self.assertEqual(rejected.headers.get("x-fin-session"), "ended")
        self.assertEqual(self.web.post(PATH, json=follow).json()["session_id"], packet["session_id"])
        self.assertEqual(len(CatalogWorker.made), 1)
        self.assertEqual(len(CatalogWorker.made[0].messages), 2)


@unittest.skipUnless(os.getenv("FINGRAPH_TEST_PI_RPC") == "1", "requires installed Pi and GraphMCP")
class SelectedModelRPC(unittest.TestCase):
    def test_selected_model_reaches_loopback_provider(self):
        from test_pi_quant_flow import ScriptedModel
        model = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedModel)
        model.calls = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LLM_PROVIDER="openai-compatible", LLM_MODEL="different-default",
                                     FINGRAPH_WEB_MODELS="local-test", FINGRAPH_AS_OF=DAY,
                                     LLM_BASE_URL=f"http://127.0.0.1:{model.server_port}/v1",
                                     LLM_API_KEY="loopback-only", FINGRAPH_WEB_CHAT="1", FINGRAPH_OFFLINE="0",
                                     FINGRAPH_PI_USAGE_DB=str(Path(tmp) / "budget.sqlite"),
                                     FINGRAPH_CHAT_TEST_TOKEN_LIMIT="1000000"))
        web = client(self, pi_worker.PiWorker)
        status = web.get(PATH+"/status").json()
        response = web.post(PATH, json={"as_of": DAY, "mode": "latest", "question": "用两家同行计算中际旭创的预测。",
                                       "model_selector": status["models"][1]["selector"]})
        self.assertEqual(response.status_code, 200, response.text[:200])
        self.assertEqual([c["model"] for c in model.calls], ["local-test"] * 3)
        self.assertEqual([t["name"] for t in response.json()["tools"]], ["business_peers", "live_forecast"])
