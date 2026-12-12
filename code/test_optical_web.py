"""Guard the web/Agent boundary between an event hypothesis and actual returns."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from research_chat import ResearchTurn


DATA = Path(__file__).resolve().parents[1] / "data"
CASE = "cohr-2026q4"
DAY = "2026-08-13"


class OpticalWebTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1", "FINGRAPH_AS_OF": "2026-11-12"}))
        self.client = self.enterContext(TestClient(create_app(DATA, persist=False), base_url="http://127.0.0.1:8000",
                                                   client=("127.0.0.1", 5000)))

    def test_catalog_respects_research_clock(self):
        with patch.dict(os.environ, {"FINGRAPH_AS_OF": "2026-08-12"}):
            result = self.client.get("/api/optical-events").json()
            self.assertNotIn(CASE, [r["event_id"] for r in result["events"]])
            self.assertEqual(self.client.get(f"/api/optical-events/{CASE}").status_code, 404)
            early = ResearchTurn(DATA, "2026-08-12")
            self.assertNotIn(CASE, [r["event_id"] for r in early.run("optical_event", {})["events"]])
        self.assertIn(CASE, [r["event_id"] for r in self.client.get("/api/optical-events").json()["events"]])

    def test_detail_and_agent_never_read_replay(self):
        with patch("optical_archive.quant.measure", side_effect=AssertionError("future quotes")) as measure:
            result = self.client.get(f"/api/optical-events/{CASE}")
            self.assertEqual(result.status_code, 200, result.text)
            details = result.json()
            self.assertEqual(details["event"]["event_date"], DAY)
            self.assertLess(details["prior_session"], DAY)
            self.assertTrue(details["companies"])
            self.assertTrue(any(row["evidence"] for row in details["companies"]))
            for row in details["companies"]:
                self.assertTrue(all(ev["available_at"] <= details["prior_session"] for ev in row["evidence"]))
            self.assertEqual(self.client.get(f"/api/optical-events/{CASE}", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            turn = ResearchTurn(DATA, DAY)
            data = turn.run("optical_event", {"event_id": CASE})
            self.assertEqual(data, details)
            self.assertFalse(any(key in json.dumps(data) for key in ("net_gap_pp", "exit_date", '"replay"', '"sensitivity"')))
            self.assertEqual(turn.artifacts[0]["type"], "table")
            self.assertTrue(turn.evidence)
            self.assertEqual(turn.context["stocks"], [])
            measure.assert_not_called()

    def test_outcomes_explicit_and_subject_to_ceiling(self):
        with patch.dict(os.environ, {"FINGRAPH_AS_OF": DAY}):
            early = self.client.get(f"/api/optical-events/{CASE}/outcome")
            self.assertEqual(early.status_code, 200, early.text)
            self.assertIsNone(early.json()["replay"]["module_pct"])
        later = self.client.get(f"/api/optical-events/{CASE}/outcome")
        self.assertEqual(later.status_code, 200, later.text)
        replay = later.json()["replay"]
        self.assertEqual(replay["status"], "complete")
        self.assertEqual((replay["entry_date"], replay["exit_date"]), ("2026-08-14", "2026-08-21"))
        self.assertEqual(replay["valid_pairs"], 3)
        self.assertAlmostEqual(replay["net_gap_pp"], -6.348, places=3)
        sensitivity = later.json()["sensitivity"]
        self.assertEqual((sensitivity["status"], sensitivity["matched"], sensitivity["supported"]),
                         ("complete", 3, 1))
        self.assertAlmostEqual(sensitivity["equal_gap_pp"], -5.94, places=2)
        may = self.client.get("/api/optical-events/cohr-2026q3/outcome").json()["sensitivity"]
        self.assertLess(may["single_gap_low_pp"], 0)
        self.assertGreater(may["single_gap_high_pp"], 0)

    def test_last_case_cannot_fill_the_missing_window(self):
        r = self.client.get("/api/optical-events/cohr-2027q1/outcome")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["replay"]["status"], "insufficient_window")
        self.assertIsNone(r.json()["replay"]["net_gap_pp"])
        self.assertNotIn("equal_gap_pp", r.json()["sensitivity"])


if __name__ == "__main__":
    unittest.main()
