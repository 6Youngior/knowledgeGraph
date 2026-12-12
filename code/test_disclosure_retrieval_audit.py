import json
from pathlib import Path
import unittest

from audit_disclosure_retrieval import measure, ranked, tokens

ROOT = Path(__file__).resolve().parents[1]


class DisclosureAuditTests(unittest.TestCase):
    def test_tokenizer_and_ranking(self):
        self.assertIn("1.6t", list(tokens("１.６Ｔ光模块")))
        self.assertEqual(ranked("样品验证", {"z:2": "样品验证", "a:3": "量产出货"}), ["z:2"])
        self.assertEqual(ranked("样品", {"z:2": "样品", "a:3": "样品"}), ["a:3", "z:2"])

    def test_counts_do_not_credit_unfound_evidence(self):
        self.assertEqual(measure(["a", "b"], ["b", "c"])["pages_to_all"], None)
        self.assertEqual(measure(list("abcdeX"), ["X"]), {"top5": list("abcde"),
                         "needed_retrieved_top5": 0, "pages_to_all": 6})

    def test_frozen_results_preserve_failure_cases(self):
        result = json.loads((ROOT / "data/ai_atlas/disclosure_retrieval_audit.json").read_bytes())
        self.assertEqual(sum(x["pages"] for x in result["documents"].values()), 141)
        self.assertEqual(result["validated_quote_pointers"], 8)
        inside = [r for r in result["cases"] if r["group"] != "unindexed"]
        outside = [r for r in result["cases"] if r["group"] == "unindexed"]
        self.assertEqual((len(inside), len(outside)), (5, 3))
        self.assertEqual((sum(r["graph"]["pages_to_all"] for r in inside),
                          sum(r["bm25"]["pages_to_all"] for r in inside)), (11, 81))
        self.assertTrue(all(r["graph"]["pages_to_all"] is None and r["bm25"]["pages_to_all"] == 1
                            for r in outside))
