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

    def test_trend_latest_stale_and_mixed_sources(self):
        stats=self.client.get("/api/research/chat/status").json()
        self.assertEqual(stats["default_as_of"], "2026-12-11")
        args = {"stocks": ["寒武纪", "中芯国际"]}
        body = self.inspect("market_history", args, "2026-12-11")
        data = body["data"]
        self.assertEqual(data["status"], "current")
        self.assertFalse(data["volume_available"])
        self.assertEqual(data["dates"][0], "2026-11-13")
        self.assertEqual(data["price_as_of"], "2026-12-11")
        row = data["stocks"][0]
        self.assertEqual(row["close"][-1], 1001.55)
        self.assertEqual(row["return_5d_pct"], -0.933738)
        self.assertEqual(row["return_20d_pct"], 2.315912)
        self.assertEqual(row["window_return_pct"], row["return_20d_pct"])
        self.assertEqual(data["stocks"][1]["adjustment"], "普通日线")
        self.assertIn("腾讯日线", body["artifacts"][0]["source"])
        self.assertIn("中芯国际普通日线", body["artifacts"][0]["source"])
        weekend=self.inspect("market_history", args, "2026-12-06")
        self.assertEqual(weekend["data"]["status"], "weekend")
        self.assertEqual(weekend["data"]["price_as_of"], "2026-12-04")
        self.assertNotIn("2026-12-11",str(weekend))
        self.assertNotIn("1001.55",str(weekend))
        with patch.dict(os.environ, {"FINGRAPH_AS_OF":"2026-12-06"}):
            limited = self.client.get("/api/research/chat/status").json()
            self.assertEqual(limited["default_as_of"], "2026-12-04")
            self.assertEqual(limited["ceiling"], "2026-12-06")
            response = self.client.post(PATH, json={"as_of": "2026-12-07", "tool": "market_history", "arguments": args})
            self.assertEqual(response.status_code, 422)
        with patch("research_prices._visible", side_effect=FileNotFoundError):
            old=self.inspect("market_history", args, "2026-12-11")
            self.assertEqual(old["data"]["price_as_of"], "2026-11-12")
            self.assertEqual(old["data"]["status"], "stale")
            self.assertIn("不能代表研究日", str(old["warnings"]))
        empty=self.inspect("market_history", args, "2020-12-30")
        self.assertEqual(empty["data"]["status"], "unavailable")
        self.assertIsNone(empty["data"]["price_as_of"])
        self.assertFalse(empty["artifacts"])
        self.assertFalse(empty["tools"][0]["ok"])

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

    def test_peer_disclosures_survive_missing_price_calendar_without_stale_returns(self):
        args = {"business": "液冷设备与系统"}
        day = "2026-11-13"
        peer = self.inspect("peer_evidence", args, day)
        self.assertTrue(peer["evidence"])
        self.assertTrue(all(not r["price_window_available"] and r["past_5d_pct"] is None for r in peer["data"]))
        self.assertIn("仅展示", str(peer["warnings"]))
        metrics = self.inspect("peer_financials", {**args, "period_end": "2026-06-30",
                                                  "stocks": ["高澜股份", "中科曙光"]}, day)
        self.assertFalse(metrics["data"]["price_window_available"])
        self.assertIsNone(metrics["data"]["end_date"])
        self.assertTrue(all(r["five_day_change_pct"] is None for r in metrics["data"]["ranked"]))
        self.assertEqual(len(metrics["data"]["ranked"]), 2)
        self.assertNotIn("None", str(metrics["artifacts"][0]["source"]))
        self.assertIn("仅展示", str(metrics["warnings"]))
        weekend = self.inspect("peer_evidence", args, "2026-10-18")
        self.assertTrue(weekend["data"][0]["price_window_available"])
        self.assertEqual(weekend["data"][0]["end_date"], "2026-10-16")
        self.assertIn("2026-10-16", weekend["artifacts"][-1]["source"])

    @unittest.skipUnless((DATA / "final_graph/industry_refresh.json").is_file(), "optional industry refresh")
    def test_refreshed_pair_does_not_leak_into_earlier_dates(self):
        args = {"stocks": ["工业富联", "神州数码"]}
        for day, missing in (("2026-08-11", 2), ("2026-08-12", 1), ("2026-08-28", 1), ("2026-08-29", 0)):
            graph = self.inspect("business_graph", args, day)
            self.assertEqual(len(graph["data"]["without_evidence"]), missing)
            self.assertEqual(bool(graph["data"]["common_business"]), not missing)
        refs = {(r["page"], r["available_at"]) for r in graph["evidence"]}
        self.assertTrue({(9, "2026-08-12"), (11, "2026-08-29")} <= refs)
        self.assertTrue(all(available <= "2026-08-29" for _, available in refs))
        h1 = self.inspect("peer_financials", {**args, "business": "AI 服务器", "period_end": "2026-06-30"},
                          "2026-08-29")
        self.assertEqual([r["parent_margin_pct"] for r in h1["data"]["ranked"]], [4.255625, 0.570716])
        self.assertEqual(h1["data"]["end_date"], "2026-08-28")

    def test_same_period_comparison_is_dated_and_does_not_use_neighboring_fiscal_periods(self):
        args = {"stocks": ["工业富联", "神州数码"], "period_end": "2026-06-30"}
        early = self.inspect("filing_trend", args, "2026-08-11")
        self.assertIsNone(early["data"]["rows"][0]["revenue_yoy_pct"])
        self.assertNotIn("557860645000", str(early))
        body = self.inspect("filing_trend", args, "2026-08-29")
        first, second = body["artifacts"][0]["rows"]
        self.assertEqual((first["revenue_yoy_pct"], first["profit_yoy_pct"], first["margin_delta_pp"]),
                         (54.634988, 95.985787, 0.897889))
        self.assertEqual({r["page"] for r in body["evidence"] if r["symbol"] == "601138.SH"}, {78, 79, 85, 86})
        self.assertIsNone(second["profit_yoy_pct"])
        self.assertIsNone(second["revenue_yoy_pct"])
        self.assertIn("神州数码 2025-06-30", str(body["warnings"]))
        self.assertNotIn("2025-12-31", str(body))

    def test_nonpositive_prior_is_not_a_percentage_growth(self):
        from research_trends import change, margin, profit_state
        self.assertIsNone(change(20, -50))
        self.assertIsNone(change(-20, 0))
        self.assertIsNone(margin(0, 20))
        self.assertEqual(profit_state(20, -50), "扭亏为盈")
        self.assertEqual(profit_state(-20, -50), "亏损收窄")
        self.assertEqual(profit_state(-50, -20), "亏损扩大")
        self.assertEqual(profit_state(20, 0), "同期为零")
        self.assertEqual(change(-20, 50), -140)

    def test_yoy_invalid_period_or_overlong_candidates_rejected(self):
        for period, symbols in (("2026-12-31", ["高澜股份"]), ("2026-03-31", ["高澜股份"]),
                                ("2026-06-30", ["高澜股份", "工业富联", "中科曙光", "神州数码"])):
            body = {"as_of": "2026-10-19", "tool": "filing_trend",
                    "arguments": {"stocks": symbols, "period_end": period}}
            self.assertEqual(self.client.post(PATH, json=body).status_code, 422)

    def test_revenue_chart_labels_period_disclosure_and_exact_yuan(self):
        args = {"stocks": ["高澜股份", "中科曙光"]}
        body = self.inspect("filing_metrics", args)
        bars, table = body["artifacts"]
        self.assertEqual(bars["series"][0]["values"], [4.936068, 74.658102])
        self.assertEqual(bars["unit"], "亿元")
        self.assertEqual(table["rows"][0]["amount_cny"], "493606783.96")
        self.assertEqual([r["available_at"] for r in body["data"]["rows"]], ["2026-08-22", "2026-08-26"])
        mixed = self.inspect("filing_metrics", args, "2026-08-24")
        self.assertIn("报告期不同", mixed["artifacts"][0]["title"])
        self.assertIn("不能直接比较", str(mixed["warnings"]))
        self.assertNotIn("2026-06-30", mixed["data"]["rows"][1]["available_periods"])
        self.assertIsNone(mixed["data"]["rows"][1]["parent_net_profit"])
        early = self.inspect("filing_metrics", args, "2020-01-01")
        self.assertFalse(early["evidence"])
        self.assertTrue(all(r["amount_cny"] is None for r in early["artifacts"][0]["rows"]))

    def test_different_coverage_denominators_and_explicit_unknowns(self):
        first = self.inspect("research_scope", {}, "2026-01-05")["data"]
        self.assertEqual(first["coverage"][1]["count"], 37)
        self.assertEqual(first["coverage"][1]["missing"], ["紫光国微"])
        now = self.inspect("research_scope", {}, "2026-11-12")["data"]
        for row in now["coverage"]:
            self.assertEqual(row["count"] + len(row["missing"]), 38)
        self.assertIn("2026-06-30", now["coverage"][-1]["dimension"])
        self.assertEqual(set(now["coverage"][-1]["missing"]), {"科华数据", "金山办公"})
        old = self.inspect("research_scope", {}, "2020-01-01")["data"]
        self.assertEqual(len(old["coverage"]), 1)
        self.assertEqual(old["coverage"][0]["count"], 0)

    def test_automatic_peer_lookup_covers_entire_visible_category(self):
        args = {"business": "服务器", "period_end": "2026-06-30", "stocks": []}
        body = self.inspect("peer_financials", args, "2026-11-12")
        peers = self.inspect("peer_evidence", {"business": args["business"]}, "2026-11-12")
        visible = {r["name"] for r in peers["data"]}
        rows = body["data"]["ranked"] + body["data"]["without_financials"]
        self.assertEqual({r["name"] for r in rows}, visible)
        self.assertFalse(body["data"]["truncated"])
        self.assertEqual(len(body["research_context"]["stocks"]), len(visible))

    def test_corrupt_archive_is_a_redacted_service_error_not_an_unhandled_exception(self):
        with patch("research_chat.GraphHistory.for_peer_research", side_effect=ValueError("private/path")):
            response = self.client.post(PATH, json={"as_of": "2026-10-19", "tool": "research_scope", "arguments": {}})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private/path", response.text)
            self.assertFalse(self.client.get("/api/research/chat/status").json()["available"])
        with patch("research_chat.ForecastReplay.comparison_dates", side_effect=ValueError("private/path")):
            response = self.client.post(PATH, json={"as_of": "2026-10-19", "tool": "peer_evidence",
                                                    "arguments": {"business": "光模块"}})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("private/path", response.text)

    def test_dates_underflowing_the_evidence_window_are_rejected(self):
        response = self.client.post(PATH, json={"as_of": "0001-01-01", "tool": "research_scope", "arguments": {}})
        self.assertEqual(response.status_code, 422)

    def test_shadow_signal_is_separate_verified_and_not_a_settlement(self):
        args = {"stocks": ["高澜股份", "中科曙光"]}
        raw = Path.read_bytes

        def only_inputs(path):
            self.assertNotIn(path.name, {"replay.json", "outcomes.json", "public_result.json"})
            return raw(path)

        with patch.object(Path, "read_bytes", only_inputs):
            result = self.inspect("shadow_signal", args, "2026-12-11")
            self.assertEqual(result["data"]["coverage"], 38)
            self.assertEqual(result["artifacts"][0]["series"][0]["values"], [1.7081034, 0.5274658])
            self.assertEqual(result["artifacts"][0]["series"][1]["values"], [1.8178712, 0.8165521])
            self.assertIn("非原 Alpha158", result["data"]["basis"])
            self.assertNotIn("net_return", str(result))
            first = self.inspect("shadow_signal", {"stocks": ["688008.SH", "高澜股份"]}, "2026-11-13")
            self.assertEqual(first["data"]["coverage"], 37)
            self.assertEqual(first["data"]["missing"], ["688008.SH"])
            self.assertEqual(first["data"]["rows"][0]["graph_5d_pct"], 0.9057405)
            self.assertNotIn("2026-12-11", str(first))
        for day in ("2026-11-12", "2026-11-14"):
            response = self.client.post(PATH, json={"tool": "shadow_signal", "as_of": day, "arguments": args})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("2026-12-11", response.text)

    def test_shadow_review_only_includes_completed_windows_and_keeps_latest_pending(self):
        before = self.inspect("shadow_review", {}, "2026-11-19")
        self.assertFalse(before["data"]["windows"])
        self.assertNotIn("2026-11-20", str(before))
        first = self.inspect("shadow_review", {}, "2026-11-20")
        self.assertEqual(len(first["data"]["windows"]), 1)
        self.assertEqual(first["data"]["windows"][0]["with_graph"], -3.873401)
        self.assertEqual(first["data"]["windows"][0]["price_only"], -4.02423)
        weekend = self.inspect("shadow_review", {}, "2026-11-21")
        self.assertEqual(weekend["data"]["through"], "2026-11-20")
        last = self.inspect("shadow_review", {}, "2026-12-11")
        info = last["data"]["summary"]
        self.assertEqual((info["scored"], info["pending"], info["graph_ahead_of_price"]), (16, 5, 6))
        self.assertEqual(info["with_graph"]["mean_independent_return_pct"], 4.700781)
        self.assertEqual(info["price_only"]["mean_independent_return_pct"], 4.761763)
        self.assertTrue(all(w["signal"] < w["entry"] < w["exit"] <= "2026-12-11" for w in last["data"]["windows"]))
        self.assertNotIn("2026-12-11", [w["signal"] for w in last["data"]["windows"]])

    def test_shadow_archive_is_sufficient_without_local_exchange_files(self):
        # Even on machines with private inputs, exercise the exact public checkout.
        import tempfile
        from shutil import copyfile
        import research_shadow
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            folder = data / "shadow_trial"
            folder.mkdir(parents=True)
            for file in ("public_signals.json", "public_result.json", "frozen_model.json"):
                copyfile(DATA / "shadow_trial" / file, folder / file)
            card = research_shadow.signal(data, "2026-12-11", ["300499.SZ"])
            self.assertEqual(card["rows"][0]["graph_5d_pct"], 1.7081034)
            report = research_shadow.review(data, "2026-11-20")
            self.assertEqual(report["summary"]["scored"], 1)
            for result in (card, report):
                self.assertEqual(result["retrieval_mode"], "archived_derived")
                self.assertIn("档案", result["basis"])
                self.assertNotIn("ledger", str(result))
                self.assertNotIn("target", str(result))
            (folder / "public_result.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                research_shadow.review(data, "2026-12-11")
            # An unavailable settlement must not block a signal-only query.
            self.assertEqual(research_shadow.signal(data, "2026-12-11", ["300499.SZ"]), card)

    def test_shadow_fails_closed_on_model_mismatch(self):
        raw = Path.read_bytes

        def tamper(path):
            return b"{}" if path.name == "frozen_model.json" else raw(path)

        with patch.object(Path, "read_bytes", tamper):
            for tool, args in [("shadow_signal", {"stocks": ["高澜股份"]}), ("shadow_review", {})]:
                response = self.client.post(PATH, json={"tool": tool, "as_of": "2026-12-11", "arguments": args})
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("frozen_model", response.text)
