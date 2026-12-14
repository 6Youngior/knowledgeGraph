"""Checks for the course showcase page and its archived replay API.

Run from the repository root:
    python -m unittest discover -s code -p "test_showcase.py" -v
"""
from __future__ import annotations

import json
import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import ROOT, create_app


class ShowcaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(create_app(ROOT / "data", persist=False))

    def test_forecast_dates_respect_the_research_ceiling(self):
        with patch.dict("os.environ", {"FINGRAPH_AS_OF": "2026-10-12"}):
            response = self.client.get("/api/forecast/dates")
        self.assertEqual(response.status_code, 200, response.text)
        dates = response.json()
        self.assertEqual(dates["latest"], "2026-10-12")
        self.assertTrue(all(day <= dates["latest"] for day in dates["dates"]))

    def test_missing_pdf_renderer_does_not_disable_chat(self):
        client = TestClient(self.client.app, base_url="http://127.0.0.1", client=("127.0.0.1", 5010))
        with patch.dict("sys.modules", {"pymupdf": None}):
            response = client.post("/api/research/report.pdf", json={
                "day": "2026-10-12", "html": "<h1>研究会话报告</h1>",
            })
            self.assertEqual(response.status_code, 503)
            self.assertIn("预览", response.json()["detail"])
            self.assertEqual(client.get("/chat").status_code, 200)

    def test_research_report_downloads_a_pdf_with_citations(self):
        import pymupdf

        client = TestClient(self.client.app, base_url="http://127.0.0.1", client=("127.0.0.1", 5010))
        response = client.post("/api/research/report.pdf", json={
            "day": "2026-10-12",
            "html": '<h1>研究会话报告</h1><p><a href="https://static.cninfo.com.cn/a.pdf#page=9">寒武纪</a></p>',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn("attachment;", response.headers["content-disposition"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        with pymupdf.open(stream=response.content, filetype="pdf") as document:
            self.assertIn("寒武纪", document[0].get_text())
            self.assertTrue(any(link.get("uri", "").endswith("#page=9") for link in document[0].get_links()))

    def test_landing_page_is_the_showcase(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers.get("content-type", ""))
        html = response.text
        self.assertIn('<span class="brand-fin">FinGragh</span><em>Agent</em>', html)
        self.assertIn("FinGraghAgent", html)
        self.assertIn("人工智能行业股票", html)
        self.assertIn("寒武纪未来五天会涨吗？", html)
        self.assertNotIn("Paper Trail", html)
        self.assertIn("从财报证据到五日预测", html)
        self.assertIn("ARCHIVE", html)
        self.assertIn("18/18", html)
        self.assertIn("65", html)
        self.assertIn("107", html)
        self.assertIn("/static/style.css", html)
        self.assertIn("/static/app.js", html)
        self.assertIn("/static/fonts/fraunces.woff2", html)
        self.assertIn("/course/FinGragh-%E6%8A%80%E6%9C%AF%E6%8A%A5%E5%91%8A.pdf", html)
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertNotIn("/api/extract", html)
        self.assertNotIn("LLM_API_KEY", html)

    def test_f02_page_ledger_matches_reconstructed_receipt(self):
        proof = ROOT / "data" / "final_benchmark" / "answer_proof.json"
        case = json.loads(proof.read_text(encoding="utf-8"))["financial"]["F02"]
        panel = self.client.get("/").text.split('id="f02">', 1)[1].split("</details>", 1)[0]
        graph = case["graph"]
        self.assertEqual(case["bm25"]["pages_examined"], 34)
        self.assertIsNone(case["bm25"]["pages"])
        self.assertIn("34 页", panel)
        self.assertEqual(len(graph["pages"]), 9)
        rows = re.findall(r"<li>(.*?)</li>", panel, re.S)
        self.assertEqual(len(rows), len(graph["ranked"]))
        for row, company in zip(rows, graph["ranked"]):
            self.assertIn(company["name"], row)
            self.assertIn(f"{company['parent_margin_pct']:.2f}%", row)
            self.assertCountEqual(re.findall(r'href="([^"]+)"', row),
                                  [p["url"] for p in graph["pages"] if p["symbol"] == company["symbol"]])
        self.assertCountEqual(re.findall(r'href="([^"]+)"', panel.split("</ol>")[1]),
                              [p["reference"]["url"] for p in case["reference_candidates"] if not p["expected"]])

    def test_static_assets_are_local(self):
        css = self.client.get("/static/style.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("--paper:", css.text)
        self.assertIn("--red:", css.text)
        self.assertNotIn("linear-gradient", css.text)
        self.assertNotIn("backdrop-filter", css.text)

        js = self.client.get("/static/app.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("/api/forecast/", js.text)
        self.assertIn("/api/stocks/business-context", js.text)
        self.assertNotIn("/api/extract", js.text)
        self.assertNotIn("/api/ingest", js.text)

        font = self.client.get("/static/fonts/fraunces.woff2")
        self.assertEqual(font.status_code, 200)
        self.assertTrue(font.content.startswith(b"wOF2"))
        self.assertGreater(len(font.content), 1000)

    def test_workbench_and_course_files_are_served(self):
        app_page = self.client.get("/app")
        self.assertEqual(app_page.status_code, 200)
        self.assertIn('id="root"', app_page.text)

        report = self.client.get("/course/FinGragh-%E6%8A%80%E6%9C%AF%E6%8A%A5%E5%91%8A.pdf")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.headers.get("content-type"), "application/pdf")
        self.assertGreater(len(report.content), 1000)

        slides = self.client.get("/course/FinGragh-%E6%9C%9F%E6%9C%AB%E6%B1%87%E6%8A%A5-%E5%83%8F%E7%B4%A0%E7%89%88.pdf")
        self.assertEqual(slides.status_code, 200)
        self.assertEqual(slides.headers.get("content-type"), "application/pdf")

    def test_archive_api_supports_the_default_case(self):
        dates = self.client.get("/api/forecast/dates").json()
        self.assertIn("2026-10-19", dates["dates"])
        self.assertEqual(dates["horizon"], 5)

        forecast = self.client.get("/api/forecast/2026-10-19").json()
        self.assertEqual(forecast["as_of"], "2026-10-19")
        self.assertEqual(forecast["basis"], "as_of_close")
        by_symbol = {row["symbol"]: row for row in forecast["predictions"]}
        self.assertIn("300499.SZ", by_symbol)
        self.assertIn("603019.SH", by_symbol)
        self.assertEqual(len(by_symbol["300499.SZ"]["forecast_pct"]), 5)
        self.assertEqual(len(by_symbol["603019.SH"]["forecast_pct"]), 5)

        outcome = self.client.get("/api/forecast/2026-10-19/outcome").json()
        self.assertEqual(outcome["as_of"], "2026-10-19")
        actuals = {row["symbol"]: row["actual_pct"] for row in outcome["outcomes"]}
        self.assertEqual(len(actuals["300499.SZ"]), 5)
        self.assertEqual(len(actuals["603019.SH"]), 5)

        graph = self.client.get(
            "/api/stocks/business-context?as_of=2026-10-19&symbols=300499.SZ,603019.SH"
        ).json()
        self.assertEqual(graph["as_of"], "2026-10-19")
        edges = graph["edges"]
        self.assertTrue(any(edge["source"] == "issuer:300499.SZ" and edge["target"] == "liquid-cooling" for edge in edges))
        self.assertTrue(any(edge["source"] == "issuer:603019.SH" and edge["target"] == "liquid-cooling" for edge in edges))
        sources = {source["id"]: source for source in graph["sources"]}
        self.assertTrue(any(source["page"] == 11 for source in sources.values()))
        self.assertTrue(any(source["page"] == 8 for source in sources.values()))

    def test_disclosure_cutoff_is_visible_on_the_correct_day_only(self):
        params = {"symbols": "300394.SZ,300502.SZ"}
        def graph(day):
            response = self.client.get("/api/stocks/business-context", params={**params, "as_of": day})
            self.assertEqual(response.status_code, 200)
            return response.json()

        before, after = graph("2026-08-18"), graph("2026-08-19")
        edge_id = "issuer:300394.SZ->transceiver"
        self.assertNotIn(edge_id, {edge["id"] for edge in before["edges"]})
        self.assertIn("issuer:300502.SZ->transceiver", {edge["id"] for edge in before["edges"]})
        edge = next(edge for edge in after["edges"] if edge["id"] == edge_id)
        self.assertEqual(edge["available_at"], "2026-08-19")
        source = next(row for row in after["sources"] if row["id"] in edge["source_ids"])
        self.assertNotIn(source["id"], {row["id"] for row in before["sources"]})
        self.assertEqual(source["page"], 12)

    def test_course_backtest_returns_comparable_archive_windows(self):
        response = self.client.get("/api/forecast/course-backtest")
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["kind"], "archived_simulation")
        old, new = report["windows"]
        self.assertEqual((old["year"], new["year"]), ("2025", "2026"))
        for window in (old, new):
            self.assertEqual([row["id"] for row in window["rows"]], ["with_graph", "price_volume", "equal_weight"])
            self.assertAlmostEqual(window["terms"]["cost_rate_per_side"], 0.001)
        self.assertLess(old["graph_minus_price_volume_pp"], 0)
        self.assertGreater(new["graph_minus_price_volume_pp"], 0)
        self.assertAlmostEqual(new["rows"][0]["net_return_pct"], 37.66, places=2)
        self.assertAlmostEqual(new["rows"][0]["max_drawdown_pct"], -38.49, places=2)

    def test_second_case_and_no_live_model_in_page(self):
        forecast = self.client.get("/api/forecast/2026-08-24").json()
        symbols = {row["symbol"] for row in forecast["predictions"]}
        self.assertIn("300394.SZ", symbols)
        self.assertIn("300502.SZ", symbols)
        graph = self.client.get(
            "/api/stocks/business-context?as_of=2026-08-24&symbols=300394.SZ,300502.SZ"
        ).json()
        edges = graph["edges"]
        self.assertTrue(any(edge["target"] == "transceiver" for edge in edges))

        page = self.client.get("/").text
        self.assertNotIn("/api/extract", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
