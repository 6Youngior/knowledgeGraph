"""The showcase example is post-selected, read-only and deliberately outside chat."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app, ROOT
import profit_case


class ProfitCaseTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1", "FINGRAPH_AS_OF": "2026-11-12"}))
        self.client = self.enterContext(TestClient(create_app(ROOT / "data", persist=False),
                                                   base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000)))

    def test_preview_only_reads_forecast(self):
        with patch("profit_case._archive", wraps=profit_case._archive) as read:
            preview = self.client.get("/api/profit-case").json()
            read.assert_called_once_with(ROOT / "data", "forecast")
        self.assertNotIn("rows", preview)
        self.assertNotIn("actual", preview["card"])
        self.assertEqual((preview["card"]["graph"], preview["card"]["price"], preview["card"]["price_rank"]),
                         (2.27084, 0.85346, 8))

    def test_first_positive_hit_and_counterexamples(self):
        result = self.client.get("/api/profit-case?reveal=true").json()
        self.assertEqual((result["sessions"], len(result["rows"]), result["hits"], result["losses"]), (201, 8, 5, 2))
        self.assertEqual(result["adjustment"], "current_qfq")
        case = result["card"]
        self.assertEqual(case, result["rows"][2])
        self.assertEqual([case[k] for k in ("day", "symbol", "entry", "exit", "start", "buy", "sell", "actual")],
                         ["2026-04-07", "000977.SZ", "2026-04-08", "2026-04-14", 59.43, 62.64, 67.95, 14.33619])
        self.assertEqual((case["shares"], case["buy_fee"], case["sell_fee"], case["profit"]), (100, 6.26, 6.8, 517.94))
        self.assertAlmostEqual(case["net_pct"], 517.94 / 6270.26 * 100)
        self.assertLess(result["rows"][0]["actual"], 0)
        self.assertGreater(result["rows"][0]["profit"], 0)
        self.assertEqual(result["rows"][-1]["profit"], -525.93)

    def test_clock_origin_and_archive_guards(self):
        url = "/api/profit-case?reveal=true"
        self.assertEqual(self.client.get(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        with patch.dict(os.environ, {"FINGRAPH_AS_OF": "2026-11-11"}):
            self.assertEqual(self.client.get(url).status_code, 404)
        with patch.dict(profit_case.DIGEST, {"history": "changed"}):
            self.assertEqual(self.client.get(url).status_code, 422)
