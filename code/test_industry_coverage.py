import unittest
from pathlib import Path

from audit_industry_coverage import audit_coverage
from final_graph import GraphHistory

DATA = Path(__file__).resolve().parents[1] / "data"


class IndustryCoverageTests(unittest.TestCase):
    def test_distinguishes_archived_observations_from_active_peer_depth(self):
        report = audit_coverage(DATA, "2026-11-12")
        businesses = [row for group in report["groups"] for row in group["businesses"]]
        member_counts = [len(row["members"]) for row in businesses]
        self.assertGreater(report["pool_size"], 0)
        self.assertGreater(report["market_stock_days"], 0)
        self.assertEqual(report["active_edges"], sum(member_counts))
        self.assertGreaterEqual(report["historical_observations_visible_by_date"], report["active_edges"])
        self.assertEqual(report["leaf_businesses_with_two_or_more_peers"], sum(n >= 2 for n in member_counts))
        self.assertEqual(report["empty_leaf_businesses"],
                         [row["business"] for row in businesses if not row["members"]])
        self.assertEqual(report["pool_size"], report["issuers_with_visible_business"] +
                         len(report["issuers_without_current_evidence"]))

    def test_recent_ai_server_evidence_has_correct_disclosure_boundary(self):
        graph = GraphHistory.for_peer_research(DATA)
        archive = GraphHistory.for_peer_research(DATA, include_refresh=False)
        for symbol, before, after, page in [
                ("601138.SH", "2026-08-11", "2026-08-12", 9),
                ("000034.SZ", "2026-08-28", "2026-08-29", 11)]:
            self.assertNotIn(symbol, graph.business_evidence(before, "ai-server"))
            evidence = graph.business_evidence(after, "ai-server")[symbol]
            self.assertEqual(evidence["page"], page)
            self.assertEqual(evidence["available_at"], after)
            self.assertTrue(evidence["url"].endswith(f"#page={page}"))
            self.assertNotIn(symbol, archive.business_evidence(after, "ai-server"))

    def test_historical_joint_audit_obeys_the_requested_cutoff(self):
        old = audit_coverage(DATA, "2024-10-31")
        new = audit_coverage(DATA, "2026-11-12")
        self.assertLess(old["historical_observations_visible_by_date"], new["historical_observations_visible_by_date"])
        self.assertLess(old["market_stock_days"], new["market_stock_days"])
        self.assertTrue(all(row["period_end"] <= old["as_of"] for row in old["recent_financial_periods"]))
        self.assertTrue(all(not row["last_evidence_available_at"] or row["last_evidence_available_at"] <= old["as_of"]
                            for row in old["issuers_without_current_evidence"]))
        with self.assertRaises(ValueError):
            audit_coverage(DATA, "2099-01-01")

if __name__ == "__main__":
    unittest.main()
