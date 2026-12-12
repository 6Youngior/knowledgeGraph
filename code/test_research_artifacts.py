"""Offline lookup and model responses share the exact same data-to-chart path."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from research_chat import chat_router

DATA = Path(__file__).resolve().parents[1] / "data"
PATH = "/api/research/chat/inspect"


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1"}, clear=True))
        self.enterContext(patch("research_chat.provider", side_effect=AssertionError("model access")))
        app = FastAPI()
        app.include_router(chat_router(DATA))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)))

    def inspect(self, name, args, day="2026-10-19"):
        response = self.client.post(PATH, json={"as_of": day, "tool": name, "arguments": args})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotIn("answer", body)
        for view in body["artifacts"]:
            self.assertEqual(view["as_of"], day)
            if view["type"] == "table":
                for row in view["rows"]:
                    self.assertEqual(set(row), {c["key"] for c in view["columns"]})
            elif view["type"] in ("bar", "line"):
                self.assertTrue(all(len(s["values"]) == len(view["labels"]) for s in view["series"]))
            else:
                self.assertEqual(view["type"], "graph")
                ids = {n["id"] for n in view["nodes"]}
                for e in view["edges"]:
                    self.assertTrue({e["source"], e["target"]} <= ids)
        self.assertTrue(all(e["available_at"] <= day for e in body["evidence"]))
        json.dumps(body, allow_nan=False)
        return body

    def test_archived_forecast_and_graph(self):
        body = self.inspect("compare_forecast", {"stocks": ["高澜股份", "中科曙光"]})
        chart, table = body["artifacts"]
        self.assertEqual(chart["series"][0]["values"], [2.32052, 1.06806])
        self.assertEqual(table["rows"][0]["delta"], -0.31838)
        self.assertNotIn("actual_pct", str(body))
        graph = self.inspect("peer_evidence", {"business": "液冷设备与系统"})
        self.assertEqual(graph["artifacts"][0]["type"], "graph")
        self.assertEqual(len(graph["artifacts"][0]["edges"]), len(graph["evidence"]))

    def test_disclosure_gaps_are_never_zero_filled(self):
        data = self.inspect("peer_financials", {"business": "光模块", "stocks": [], "period_end": "2026-06-30"},
                            "2026-08-24")
        rows = data["artifacts"][0]["rows"]
        self.assertEqual(rows[0]["parent_margin_pct"], 42.585261)
        self.assertIsNone(next(r["revenue"] for r in rows if r["name"] == "新易盛"))
        self.assertIn("新易盛", str(data["warnings"]))
        latest = self.inspect("filing_metrics", {"stocks": ["高澜股份"]})
        self.assertEqual(latest["artifacts"][0]["rows"][0]["amount_cny"], "493606783.96")

    def test_closed_windows_and_denominators(self):
        body = self.inspect("backtest", {})
        self.assertEqual(len(body["artifacts"][0]["rows"]), 3)
        self.assertNotIn("2026-11-11", str(body))
        self.assertEqual(len(self.inspect("backtest", {}, "2026-11-12")["artifacts"][0]["rows"]), 6)
        matched = self.inspect("benchmark", {})["artifacts"][0]
        self.assertEqual([r["pages"] for r in matched["rows"]], [65, 118])
        self.assertIn("7 题", matched["columns"][-1]["label"])
        self.assertEqual([r["correct"] for r in matched["rows"]], ["7/9", "8/9"])

    def test_business_graph_changes_on_disclosure_day(self):
        args = {"stocks": ["高澜股份", "中科曙光"]}
        before = self.inspect("business_graph", args, "2026-08-25")
        after = self.inspect("business_graph", args, "2026-08-26")
        self.assertEqual(before["data"]["common_business"], [])
        self.assertEqual(after["data"]["common_business"], ["液冷设备与系统"])
        self.assertNotIn("1225507613.PDF", str(before))
        self.assertIn("1225507613.PDF#page=8", str(after))
        self.assertTrue(before["warnings"])

    def test_scope_separates_fixed_pool_and_visible_businesses(self):
        before = self.inspect("research_scope", {}, "2020-01-01")
        self.assertEqual(before["data"]["covered"], 0)
        self.assertEqual(before["data"]["forecast_days"], 0)
        self.assertEqual(before["data"]["businesses"], [])
        now = self.inspect("research_scope", {})
        self.assertEqual(now["data"]["pool_size"], 38)
        self.assertTrue(now["data"]["forecast_available"])
        self.assertEqual(max(now["data"]["recent_visible_dates"]), "2026-10-19")

    def test_market_chart_tracks_only_visible_sessions(self):
        args = {"stocks": ["高澜股份", "中科曙光"], "lookback": 5}
        body = self.inspect("market_history", args)
        line, table = body["artifacts"]
        self.assertEqual(len(line["labels"]), 6)
        self.assertEqual(line["labels"][-1], "2026-10-19")
        self.assertEqual(line["series"][0]["values"][0], 0)
        self.assertEqual(table["rows"][0]["window_return_pct"], -6.855707)
        self.assertAlmostEqual(table["rows"][0]["max_drawdown_pct"], (25.91 / 28.5 - 1) * 100, places=5)
        weekend = self.inspect("market_history", args, "2026-10-18")
        self.assertEqual(weekend["data"]["price_as_of"], "2026-10-16")
        self.assertIn("2026-10-16", str(weekend["warnings"]))

    def test_missing_prices_do_not_create_fake_zero_returns(self):
        context = {"dates": [f"2026-10-{day}" for day in (12, 13, 14, 15, 16, 19)],
                   "price_as_of": "2026-10-19", "as_of": "2026-10-19",
                   "stocks": [{"symbol": "300499.SZ", "close": [None, 20, 19, 20, 23, 24]}]}
        with patch("research_chat.ForecastReplay.market_context", return_value=context):
            body = self.inspect("market_history", {"stocks": ["高澜股份"], "lookback": 5})
        self.assertEqual(body["artifacts"][0]["series"][0]["values"], [None] * 6)
        row = body["artifacts"][1]["rows"][0]
        self.assertIsNone(row["window_return_pct"])
        self.assertIsNone(row["max_drawdown_pct"])
        self.assertIn("缺失", str(body["warnings"]))

    def test_no_model_or_override_route(self):
        for tool, args in [("reveal", {}), ("backtest", {"as_of": "2099-01-01"}),
                           ("filing_metrics", {"stocks": ["unknown"]})]:
            body = {"as_of": "2026-10-19", "tool": tool, "arguments": args}
            self.assertEqual(self.client.post(PATH, json=body).status_code, 422)
        self.assertEqual(self.client.post(PATH, json=body, headers={"origin": "null"}).status_code, 403)

    def test_posthoc_audits_not_in_historical_session(self):
        for tool in ("benchmark", "backtest"):
            body = self.inspect(tool, {}, "2026-11-11")
            self.assertNotIn("audit", body["data"])
            self.assertNotIn("audit_error", body["data"])
            with patch("research_chat.supplement", side_effect=ValueError("internal path")):
                body = self.inspect(tool, {}, "2026-11-12")
                self.assertNotIn("internal path", str(body))
                self.assertIn("不匹配", str(body["warnings"]))
                self.assertTrue(body["artifacts"])

    @unittest.skipUnless((DATA / "final_forecast/signal_stress.json").is_file(), "optional stress archive")
    def test_stress_stays_separate_from_original_strategy(self):
        body = self.inspect("backtest", {}, "2026-11-12")
        original, stress = body["artifacts"]
        self.assertEqual(len(original["rows"]), 6)
        self.assertEqual(len(stress["rows"]), 6)
        first = stress["rows"][0]
        self.assertEqual((first["median"], first["positive"], first["ahead"]), (2.767499, "3/5", "4/5"))
        self.assertEqual(stress["rows"][1]["median"], -1.91396)
        with patch("research_supplements.hashlib"):
            body = self.inspect("backtest", {}, "2026-11-12")
            self.assertNotIn("audit", body["data"])
            self.assertEqual(body["artifacts"], [original])

    @unittest.skipUnless((DATA / "final_benchmark/rag_pair_audit.json").is_file(), "optional RAG archive")
    def test_fixed_rag_answer_union_is_not_a_new_evaluation(self):
        body = self.inspect("benchmark", {}, "2026-11-12")
        self.assertEqual([r["correct"] for r in body["artifacts"][-1]["rows"]], ["10/12", "8/12", "11/12"])
        self.assertIn("事后", str(body["warnings"]))
        self.assertEqual(body["data"]["studies"]["peer_financial"]["same_quality"]["questions"], 7)
