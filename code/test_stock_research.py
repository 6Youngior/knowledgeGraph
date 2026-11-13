"""Business screening and portfolio integration against independent fixtures."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app
from stock_research import StockResearch
from test_market_analytics import _write_market


class StockResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        source = {"id": "src:report", "title": "业务报告", "text": "甲公司和乙公司均提供中央处理器。乙公司提供GPU。",
                  "url": "https://example.test/report.pdf", "published_at": "2026-01-01",
                  "retrieved_at": "2026-01-01T00:00:00+08:00"}
        graph = {"nodes": [
            {"id": "company:a", "label": "甲公司正式名称", "aliases": ["甲股"], "type": "Company", "source_ids": [source["id"]]},
            {"id": "company:b", "label": "乙股", "type": "Company", "source_ids": [source["id"]]},
            {"id": "product:cpu", "label": "中央处理器", "type": "Product", "source_ids": [source["id"]]},
            {"id": "product:gpu", "label": "GPU", "type": "Product", "source_ids": [source["id"]]},
        ], "edges": [], "events": []}
        for i, (company, product, quote) in enumerate([
            ("a", "cpu", "甲公司和乙公司均提供中央处理器"),
            ("b", "cpu", "甲公司和乙公司均提供中央处理器"),
            ("b", "gpu", "乙公司提供GPU"),
        ]):
            graph["edges"].append({"id": f"edge:{i}", "source": f"company:{company}",
                                   "target": f"product:{product}", "type": "PRODUCES",
                                   "evidence": quote, "source_ids": [source["id"]], "disclosed_at": "2026-01-01"})
        self.write("knowledge_graph.json", graph)
        self.write("sources.json", [source])
        self.write("universe.json", {"generated_at": "2026-01-01", "securities": [
            {"symbol": "A", "name": "甲股", "market": "A", "segment": "光模块"},
            {"symbol": "B", "name": "乙股", "market": "A", "segment": "光模块"},
        ]})
        days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(80)]
        _write_market(self.root / "research_market", {
            "A": [(d, 100 + i) for i, d in enumerate(days)],
            "B": [(d, 100 + 2 * i) for i, d in enumerate(days)],
        }, available_at="2026-03-21")

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def test_explicit_business_matching_aliases_and_scope_labels(self):
        research = StockResearch(self.root, "2026-03-21")
        self.assertEqual({r["symbol"] for r in research.screen("CPU")["rows"]}, {"A", "B"})
        self.assertEqual([r["symbol"] for r in research.screen("GPU")["rows"]], ["B"])
        self.assertEqual(research.screen("光模块")["rows"], [])
        row = research.screen("甲股")["rows"][0]
        self.assertEqual(row["company_id"], "company:a")
        self.assertEqual(row["evidence"][0]["url"], "https://example.test/report.pdf")
        self.assertEqual(row["metrics"]["observations"], 60)

    def test_shared_product_and_buy_hold_exposure(self):
        result = StockResearch(self.root, "2026-03-21").portfolio(["A", "B"], [0.7, 0.3], 20)
        self.assertTrue(result["found"])
        self.assertEqual(result["business_overlap"], [{"product_id": "product:cpu", "label": "中央处理器",
                                                      "symbols": ["A", "B"], "weight": 1.0}])
        self.assertAlmostEqual(result["curve"][-1]["equity"], 0.7 * (179 / 159) + 0.3 * (258 / 218))

    def test_early_snapshot_hides_metrics_but_keeps_public_business(self):
        research = StockResearch(self.root, "2026-03-20")
        rows = research.screen("CPU")["rows"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["metrics"]["return_20d"] is None for r in rows))
        self.assertFalse(research.portfolio(["A", "B"], lookback=20)["found"])
        self.assertEqual(StockResearch(self.root, "2025-12-31").screen()["rows"], [])

    def test_http_contract_and_graph_share_filtered_facts(self):
        with TestClient(create_app(self.root, persist=False)) as client:
            screen = client.get("/api/stocks/screen?query=GPU&as_of=2026-03-21")
            self.assertEqual(screen.status_code, 200)
            self.assertEqual(screen.json()["matched_count"], 1)
            graph = client.get("/api/stocks/graph?symbols=A,B&as_of=2026-03-21").json()
            self.assertEqual(len(graph["edges"]), 3)
            self.assertEqual(len(graph["sources"]), 1)
            self.assertEqual(client.get("/api/stocks/graph?symbols=UNKNOWN").status_code, 422)
            result = client.post("/api/portfolio/analyze", json={"symbols": ["A", "B"], "lookback": 20})
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json()["found"])
            invalid = client.post("/api/portfolio/analyze", json={"symbols": ["A", "B"], "weights": [True, 0]})
            self.assertEqual(invalid.status_code, 422)
            self.assertEqual(client.get("/api/stocks/screen?sort_by=made_up").status_code, 422)


if __name__ == "__main__":
    unittest.main()
