"""Same-turn retries and partial tool output: actual local market data, no provider."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from live_quant import live_forecast
from pi_chat import package, pi_chat_router
from pi_worker import PiRateLimit
from test_pi_chat import BASE, DATA, DAY, PATH, FakeWorker

TEXT = "按最新条件重算。\n[[图表:live_forecast]]"


def call(data, name="live_forecast"):
    return {"name": name, "ok": data is not None, "data": data, "type": "tool_end"}


class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def run(peers):
            return call(live_forecast(DATA, DAY, DAY, ["中际旭创"], peers, "光模块"))
        cls.both = run(["新易盛", "光迅科技"])
        cls.one = run(["新易盛"])

    def test_repeated_forecast_one_chart_latest_sources_both_receipts(self):
        # The 25th call must not be silently discarded.
        got = package(TEXT, [self.both] * 24 + [self.one], DAY, "test")
        self.assertEqual(len(got["tools"]), 24)
        self.assertTrue(got["warnings"])
        earlier, last = got["tool_details"][-2:]
        self.assertIn("+2.89%", earlier["summary"])
        self.assertTrue(earlier["superseded"])
        self.assertIn("光迅科技", earlier["summary"])
        self.assertIn("+2.60%", last["summary"])
        self.assertNotIn("光迅科技", last["summary"])
        self.assertEqual({got["evidence"][i]["symbol"] for i in last["source_indices"]},
                         {"300308.SZ", "300502.SZ"})
        chart, = got["artifacts"]
        self.assertEqual(chart["tool_index"], 23)
        self.assertAlmostEqual(chart["series"][1]["values"][-1], 2.60, 2)
        self.assertEqual(got["answer_blocks"][-1], {"type": "artifact", "artifact_index": 0})

    def test_bad_retry_does_not_publish_previous_success(self):
        for invalid in (None, {"status": "unavailable"}, dict(self.one["data"], as_of="2099-01-01"),
                        dict(self.one["data"], predictions=[])):
            got = package(TEXT, [self.both, call(invalid)], DAY, "test")
            self.assertFalse(got["tools"][-1]["ok"])
            self.assertFalse(got["artifacts"])
            self.assertFalse(got["evidence"])
            self.assertIn("未沿用", got["warnings"][0])
            self.assertEqual(len(got["answer_blocks"]), 1)

    def test_no_hit_archive_partial_and_disclosure_sources(self):
        result = live_forecast(DATA, DAY, DAY, ["中际旭创", "寒武纪"], business="光模块")
        ref = result["evidence"][0]
        calls = [call({"status": s}, "search_disclosure_pages")
                 for s in ("not_found", "no_visible_documents", "archive_unavailable")]
        calls += [call({"found": False}, "sector_timing"), call(None, "industry_chain"),
                  call({"status": "matched", "rows": [ref, dict(ref, available_at="2099-01-01")]},
                       "search_disclosure_pages"), call(result)]
        got = package(TEXT, calls, DAY, "test")
        self.assertEqual([t["ok"] for t in got["tools"]], [False]*5+[True, True])
        self.assertEqual([d["status"] for d in got["tool_details"]], [
            "not_found", "no_visible_documents", "archive_unavailable", "not_found", "failed", "ok", "partial"])
        self.assertEqual(got["tool_details"][-2]["source_indices"], [0])
        self.assertEqual(got["tool_details"][-1]["excluded"], ["688256.SH"])
        self.assertNotIn("2099", json.dumps(got["evidence"]))
        self.assertIn("688256.SH", got["warnings"][0])

    def post(self, prompt):
        with (patch.dict("os.environ", {"FINGRAPH_AS_OF": DAY}), patch.object(FakeWorker, "active", True),
              patch.object(FakeWorker, "prompt", prompt)):
            router, close = pi_chat_router(DATA, worker_type=FakeWorker)
            app = FastAPI()
            app.include_router(router)
            app.router.add_event_handler("shutdown", close)
            with TestClient(app, base_url=BASE, client=("127.0.0.1", 40000)) as client:
                return client.post(PATH, json={"question": "重新预测", "as_of": DAY})

    def test_rate_limit_preserves_verified_output_without_model_or_handle(self):
        async def interrupted(worker, question):
            yield dict(self.one, args={"token": "not-for-browser"})
            yield {"type": "text", "text": "not-for-browser"}
            raise PiRateLimit("限流")

        res = self.post(interrupted)
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.headers["X-Fin-Session"], "ended")
        out = res.json()["partial"]
        self.assertTrue(out["artifacts"])
        self.assertTrue(out["evidence"])
        self.assertNotIn("session_id", out)
        self.assertNotIn("answer", out)
        self.assertNotIn("not-for-browser", res.text)

    def test_parallel_and_incomplete_calls_use_invocation_order(self):
        async def reordered(worker, question):
            for i in ("a", "b"):
                yield {"type": "tool_start", "name": "live_forecast", "id": i}
            yield dict(self.one, id="b")
            yield dict(self.both, id="a")
            yield {"type": "done", "text": TEXT}

        async def pending(worker, question):
            yield self.both
            yield {"type": "tool_start", "name": "live_forecast", "id": "b"}
            raise PiRateLimit("限流")

        self.assertIn("+2.60%", self.post(reordered).json()["tool_details"][-1]["summary"])
        self.assertFalse(self.post(pending).json()["partial"]["artifacts"])

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for report tests")
    def test_cards_and_session_report_including_old_saved_turns(self):
        good = package(TEXT, [self.both, self.one], DAY, "test")
        older = package(TEXT, [self.both], DAY, "test")["artifacts"]
        failed = package(TEXT, [self.both, call(None)], DAY, "test")
        js = """
          const nodes={};
          global.document={getElementById:id=>nodes[id]??={showModal(){},replaceChildren(x){this.result=x.textContent}}};
          global.window={FinView:{
            pct:x=>x.toFixed(2)+"%",
            el:(t,c,value)=>({value,children:[],setAttribute(){},append(...items){this.children.push(...items)}})
          },FinResults:{snapshot:p=>({...p,entries:[]}),prose:s=>({textContent:s,querySelectorAll:()=>[]})}};
          require("./chat-report.js");
          const results=JSON.parse(require("fs").readFileSync(0,"utf8")).map(payload=>{
            const report=window.FinChatReport;
            report.openSession({title:"test",day:payload.as_of,turns:[{req:{label:"test"},payload}]});
            return [JSON.stringify(report.highlights(payload,payload.tools)),nodes["session-report-body"].result];
          });
          console.log(JSON.stringify(results));
        """
        inputs = [good, dict(good, artifacts=older + good["artifacts"]), dict(failed, artifacts=older)]
        check = subprocess.run(["node", "-e", js], cwd=Path(__file__).resolve().parents[1] / "site",
                               text=True, encoding="utf-8", input=json.dumps(inputs), check=True,
                               capture_output=True, timeout=10)
        current, legacy, retry = json.loads(check.stdout)
        for value in current + legacy:
            self.assertIn("2.60%", value)
            self.assertNotIn("2.89%", value)
        self.assertEqual(retry[0], "null")
        self.assertNotIn("2.89%", retry[1])


if __name__ == "__main__":
    unittest.main()
