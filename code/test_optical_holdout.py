import copy
import unittest
from unittest.mock import patch

import optical_holdout as audit


class OpticalHoldout(unittest.TestCase):
    def test_absent_is_not_unknown_or_correct(self):
        a = {"m": audit.absent("not_indexed")}
        b = {"m": {"role": "unknown", "pages": [1]}}
        missing = audit.metrics([(a, "unknown"), (a, "module")], "m")
        self.assertIsNone(missing["exact"])
        self.assertEqual(missing["covered_all"], 0)
        self.assertIsNone(missing["known_precision"])
        self.assertEqual(missing["known_recall"], 0)
        mixed = audit.metrics([(a, "unknown"), (b, "unknown"), (b, None)], "m")
        self.assertEqual((mixed["exact"], mixed["covered_scored"], mixed["covered_all"]), (1, 1, 2))
        self.assertIsNone(mixed["known_recall"])

    def test_prior_never_uses_same_day(self):
        doc = dict(symbol="300308.SZ", available_at="2026-03-31", id="new")
        self.assertEqual(audit.prior(doc)["available_at"], "2025-08-27")
        row = dict(symbol=doc["symbol"], role="module", evidence=[
            dict(source_id="old", available_at=doc["available_at"], page=1)])
        with patch.object(audit.base.graph, "classify", return_value=[row]):
            with self.assertRaisesRegex(ValueError, "leaking"):
                audit.prior(doc)
            row["evidence"][0].update(source_id=doc["id"], available_at="2025-08-27")
            with self.assertRaisesRegex(ValueError, "leaking"):
                audit.prior(doc)

    def test_old_catalogue_and_duplicates_rejected(self):
        docs = audit.load("manifest.json")
        old = audit.base.load("predictions.json")["rows"][0]
        for k in ("id", "url", "pdf_sha256", "text_sha256"):
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "reused"):
                audit.check_sources([dict(docs[0], **{k: old[k]})])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.check_sources(docs + docs[:1])
        with self.assertRaisesRegex(ValueError, "metadata"):
            audit.check_sources([dict(docs[0], available_at="1999-01-01")])

    def test_only_current_pages_are_read(self):
        doc = audit.load("manifest.json")[0]
        with patch.object(audit.base, "read_pages", return_value=[
                "公司生产销售光器件。"] * 3 + ["公司生产销售光模块。"]), \
                patch.object(audit.base, "rank", return_value=[3, 2, 1, 4]), \
                patch.object(audit, "load", side_effect=AssertionError("read reviews")):
            row, = audit.predict([doc], None)["rows"]
        self.assertEqual(row["search_rules"]["role"], "component")
        self.assertEqual(row["search_rules"]["pages"], [3, 2, 1])
        for m in ("graph", "graph_pages_rules"):
            self.assertEqual(row[m], audit.absent("not_indexed"))

    def test_temporal_comparison_has_identical_prior_source(self):
        pred = audit.load("predictions.json", "temporal")
        reviews = audit.load("reviews.json", "temporal")
        summary = audit.score(pred, reviews, "temporal")
        self.assertEqual(summary, audit.load("summary.json", "temporal"))
        for r in pred["rows"]:
            self.assertEqual(r["prior_graph"], audit.prior(r))
            old = r["prior_source"]
            self.assertLess(old["available_at"], r["published_at"])
            self.assertEqual(old["symbol"], r["symbol"])
            self.assertNotEqual(old["id"], r["id"])
            self.assertEqual(r["prior_graph"]["pages"], r["prior_graph_pages_rules"]["pages"])
            for m in (*audit.PRIOR_READERS, "prior_graph"):
                self.assertEqual(r[m]["source_id"], old["id"])
                self.assertLessEqual(len(r[m]["pages"]), audit.base.CAP)
                self.assertTrue(all(1 <= p <= old["pages"] for p in r[m]["pages"]))
        reviews["T01"][0]["reason"] += " changed"
        with self.assertRaisesRegex(ValueError, "archive drift"):
            audit.score(pred, reviews, "temporal")

    def test_frozen_replay(self):
        pred, reviews = audit.load("predictions.json"), audit.load("reviews.json")
        self.assertEqual(audit.score(pred, reviews), audit.load("summary.json"))
        for r in pred["rows"]:
            self.assertEqual(r["prior_graph"], audit.prior(r))
            self.assertLessEqual(len(r["search_rules"]["pages"]), audit.base.CAP)
            self.assertTrue(all(1 <= p <= r["pages"] for p in r["search_rules"]["pages"]))
        bad = copy.deepcopy(pred)
        bad["rows"][0]["search_rules"]["pages"] = [-1]
        with self.assertRaisesRegex(ValueError, "frozen"):
            audit.score(bad, reviews)
        with self.assertRaisesRegex(ValueError, "cohort"):
            audit.score(pred, {})
        reviews[next(iter(reviews))][0]["pages"] = [0]
        with self.assertRaisesRegex(ValueError, "review"):
            audit.score(pred, reviews)


if __name__ == "__main__":
    unittest.main()
