"""Offline regression: screen against raw dated observations and paired forecast endpoints."""
import json
import os
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from research_chat import ResearchTurn, chat_router


DATA = Path(__file__).resolve().parents[1] / "data"
INSPECT = "/api/research/chat/inspect"


class CutoffTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1", "FINGRAPH_AS_OF": "2026-11-13"}, clear=True))
        self.enterContext(patch("research_chat.ForecastReplay.reveal", side_effect=AssertionError("settlement")))
        app = FastAPI()
        app.include_router(chat_router(DATA))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)))

    def inspect(self, day, business, tool="screen_forecast", status=200, **kwargs):
        response = self.client.post(INSPECT, json={"tool": tool, "as_of": day,
                                                  "arguments": {"business": business, **kwargs}})
        self.assertEqual(response.status_code, status, response.text[:200])
        if status != 200:
            return
        body = response.json()
        for r in body["evidence"]:
            self.assertLessEqual(r["available_at"], day)
            self.assertTrue(r["url"].endswith(f"#page={r['page']}"))
        return body

    def test_chip_addition_and_archive_end(self):
        before = self.inspect("2026-08-17", "AI 加速芯片")
        after = self.inspect("2026-08-18", "AI 加速芯片")
        self.assertEqual([r["name"] for r in before["data"]["rows"]], ["海光信息", "寒武纪"])
        self.assertNotIn("603893.SH", str(before))
        self.assertEqual([r["name"] for r in after["data"]["rows"]], ["瑞芯微", "海光信息", "寒武纪"])
        self.assertEqual(after["data"]["rows"][0]["source"]["page"], 10)
        self.assertEqual(after["evidence"], [r["source"] for r in after["data"]["rows"]])
        for day, last in [("2026-08-29", "2026-08-28"), ("2026-11-13", "2026-11-12")]:
            body = self.inspect(day, "AI 加速芯片")
            d = body["data"]
            self.assertEqual((d["forecast_available"], d["eligible_count"], d["covered_count"]), (False, 3, 0))
            self.assertEqual((d["rows"], d["recent_visible_dates"][-1]), ([], last))
            self.assertEqual({r["name"] for r in d["missing"]}, {"海光信息", "寒武纪", "瑞芯微"})
            self.assertEqual(body["research_context"]["stocks"], [])
            self.assertIn("未改用其他日期", body["warnings"][0])

    def test_forecast_date_does_not_imply_an_issuer_is_covered(self):
        for business, n in [("安全芯片", 1), ("存储芯片", 2)]:
            body = self.inspect("2026-01-14", business)
            d = body["data"]
            self.assertTrue(d["forecast_available"])
            self.assertEqual((d["eligible_count"], d["covered_count"], len(d["rows"])), (n, n-1, n-1))
            self.assertEqual([r["name"] for r in d["missing"]], ["紫光国微"])
            self.assertNotIn("graph_5d_pct", d["missing"][0])
            self.assertIn("因缺少完整预测未参与排名：紫光国微", body["warnings"])
            restored = self.inspect("2026-01-15", business)["data"]
            self.assertEqual((restored["covered_count"], restored["missing"]), (n, []))

    def test_half_year_is_not_disclosure_day(self):
        def lookup(day, status=200):
            return self.inspect(day, "光模块", "peer_financials", status, period_end="2026-06-30",
                                stocks=["300308.SZ", "300502.SZ", "002281.SZ", "300394.SZ", "688498.SH"])
        lookup("2026-06-29", 422)
        for day, ranked, absent in [("2026-08-18", [], ["300394.SZ", "688498.SH"]),
                                    ("2026-08-19", ["天孚通信"], ["688498.SH"]),
                                    ("2026-08-24", ["天孚通信", "中际旭创", "光迅科技"], ["688498.SH"])]:
            body = lookup(day)
            d = body["data"]
            self.assertEqual(d["eligible_count"], 5 - len(absent))
            self.assertEqual(d["without_evidence"], absent)
            self.assertEqual([r["name"] for r in d["ranked"]], ranked)
            self.assertEqual(len(d["without_financials"]), d["eligible_count"] - len(ranked))
            self.assertIn("新易盛", [r["name"] for r in d["without_financials"]])
            for r in d["without_financials"]:
                self.assertEqual(r["reason"], "period_unavailable")
                self.assertNotIn("parent_margin_pct", r)
            self.assertIn("缺少指定期间可用的财务指标", str(body["warnings"]))

    def test_every_archive_session_and_business(self):
        # Independent oracle: no GraphHistory lookup, forecast service or settlement file.
        base, *updates = [json.loads((DATA / "final_graph" / f"{name}.json").read_bytes())
                          for name in ("research_graph", "peer_disclosures", "industry_refresh")]
        reports = {r["id"]: r for part in [base, *updates] for r in part["reports"]}
        observations = sorted((r for part in [base, *updates] for r in part["observations"]),
                              key=lambda r: (r["available_at"], r["source_id"]))
        names = {r["symbol"]: r["name"] for r in base["companies"]}
        dates = json.loads((DATA / "final_forecast/forecast.json").read_bytes())["dates"]
        counts = Counter()
        for day, snapshot in dates.items():
            turn = ResearchTurn(DATA, day)
            earliest = (date.fromisoformat(day) - timedelta(days=550)).isoformat()
            visible = {}
            for r in observations:
                if earliest <= r["available_at"] <= day:
                    visible.setdefault(r["category_id"], {})[r["symbol"]] = r
            scores = {r["symbol"]: (r["forecast_pct"][4], r["price_volume_forecast_pct"][4])
                      for r in snapshot["predictions"] if r.get("forecast_pct") and r.get("price_volume_forecast_pct")}
            for category in base["categories"]:
                with self.subTest(day=day, category=category["id"]):
                    pool = visible.get(category["id"], {})
                    ranked = sorted((s for s in pool if s in scores and None not in scores[s]),
                                    key=lambda s: (-scores[s][0], s))
                    missing = set(pool) - set(ranked)
                    d = turn.run("screen_forecast", {"business": category["label"], "top_n": 3})
                    self.assertEqual((d["pool_size"], d["eligible_count"], d["covered_count"]),
                                     (len(names), len(pool), len(ranked)))
                    self.assertEqual({r["symbol"] for r in d["missing"]}, missing)
                    self.assertEqual([r["symbol"] for r in d["rows"]], ranked[:3])
                    ties = [names[s] for s in ranked[3:] if scores[s][0] == scores[ranked[2]][0]]
                    self.assertEqual(d["omitted_ties"], ties)
                    for row in d["rows"] + d["missing"]:
                        s = row["symbol"]
                        obs = pool[s]
                        doc = reports[obs["source_id"]]
                        self.assertEqual((doc["symbol"], doc["available_at"]), (s, obs["available_at"]))
                        self.assertEqual(row["source"], {"symbol": s, "page": obs["page"], "quote": obs["quote"][:220],
                            "url": f"{doc['url']}#page={obs['page']}", "title": doc["title"], "available_at": doc["available_at"]})
                        if s in missing:
                            self.assertNotIn("rank", row)
                            continue
                        self.assertEqual((row["graph_5d_pct"], row["price_volume_5d_pct"]), scores[s])
                        for i, key in enumerate(("rank", "baseline_rank")):
                            self.assertEqual(row[key], 1 + sum(scores[v][i] > scores[s][i] for v in ranked))
                    counts["no_evidence" if not pool else "unscored" if not ranked else
                           "partial" if missing else "paired"] += 1
        self.assertEqual(counts, {"paired": 4958, "partial": 8, "no_evidence": 1443, "unscored": 8})
        print("Historical session × category checks:", dict(counts))


if __name__ == "__main__":
    unittest.main()
