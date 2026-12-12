"""Offline tests: original benchmark text, no credentials or PDF cache needed."""
import json
import unittest

from audit_rag_pair import DATA, REPORT, build, check_source, grade, key, replay_rows


class RagPairAuditTests(unittest.TestCase):
    def test_end_to_end(self):
        result = build()
        self.assertEqual(result, json.loads((DATA / REPORT).read_bytes()))
        self.assertEqual((result["tasks"], result["expected_count"]), (12, 44))
        self.assertEqual([result["summary"][name]["complete"] for name in ("graph", "rag", "union")],
                         [8, 10, 11])
        self.assertEqual([p["id"] for p in result["cases"] if p["graph_additions"]], ["T01"])
        self.assertEqual([p["id"] for p in result["cases"] if not p["results"]["union"]["complete"]], ["T11"])
        self.assertEqual(result["separate_financial_task"]["bm25"]["pages_all"], 185)

    def test_preserve_mistakes_and_no_oracle_deduplication(self):
        original = {"symbol": "A", "source_id": "old", "page": 1, "quote": "x", "change_pct": 9}
        graph = {s: {"source_id": "new", "page": 1, "quote": "y"} for s in ("A", "B")}
        returns = {"A": 2, "B": 3}
        merged = replay_rows([original], graph, returns)
        self.assertEqual(merged[1], original)
        verified = {key(r) for r in merged}
        self.assertFalse(grade(merged, ["B", "A"], returns, verified)["complete"])  # wrong number
        self.assertEqual(grade(merged, ["A"], returns, verified)["extra"], ["B"])
        with self.assertRaises(ValueError):
            replay_rows([original, original], graph, returns)

    def test_reject_future_or_expired_citation(self):
        catalog = {"x": {"symbol": "A", "available_at": "2025-01-02", "published_at": "2025-01-01",
                         "version_status": "original_filing", "pages": 10, "url": "test"}}
        row = {"symbol": "A", "source_id": "x", "page": 1, "quote": "quote",
               "evidence": {"url": "test#page=1", "available_at": "2025-01-02"}}
        self.assertFalse(check_source(row, catalog, "2025-01-01"))
        self.assertTrue(check_source(row, catalog, "2025-01-02"))
        self.assertFalse(check_source(row, catalog, "2027-01-02"))
        self.assertFalse(check_source({**row, "symbol": "B"}, catalog, "2025-01-02"))


if __name__ == "__main__":
    unittest.main()
