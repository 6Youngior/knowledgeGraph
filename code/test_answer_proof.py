"""Proof of source, task scope, no future dates, answer matching and missing trace handling."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest

from audit_answer_proof import DATA, FILE, build, load, receipt


class AnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = build()

    def test_exact_replay(self):
        self.assertEqual(self.proof, json.loads((DATA / FILE).read_bytes()))
        self.assertEqual(len(self.proof["financial"]), 9)
        self.assertEqual(len(self.proof["generative"]), 12)

    def test_graph_pages_are_not_gold_or_bm25_trace(self):
        financial = self.proof["financial"]
        for row in financial.values():
            self.assertIsNone(row["bm25"]["pages"])
            seen = {(p["source_id"], p["page"]) for p in row["graph"]["pages"]}
            self.assertEqual(len(seen), row["graph"]["pages_examined"])
        case = financial["F02"]
        self.assertEqual(case["bm25"]["pages_examined"], 34)
        self.assertEqual(case["bm25"]["ranked_symbols"], ["300502.SZ", "300308.SZ", "002281.SZ"])
        self.assertEqual(case["graph"]["ranked_symbols"], case["bm25"]["ranked_symbols"])
        self.assertEqual([r["parent_margin_pct"] for r in case["graph"]["ranked"]],
                         [31.717201, 21.840075, 6.710715])
        self.assertEqual({(p["symbol"], p["page"]) for p in case["graph"]["pages"]},
                         {(sym, pg) for sym, pages in (("300502.SZ", (9, 45, 46)),
                          ("300308.SZ", (10, 61, 62)), ("002281.SZ", (12, 47, 48))) for pg in pages})
        self.assertEqual(next(r["reference"]["page"] for r in case["reference_candidates"]
                              if r["symbol"] == "002281.SZ"), 16)

    def test_cutoff_and_missing_members(self):
        for group in ("financial", "generative"):
            for row in self.proof[group].values():
                refs = [r["reference"] for r in row["reference_candidates"] if r["reference"]]
                if group == "financial":
                    refs.extend(row["graph"]["pages"])
                else:
                    refs.extend(r for mode in ("rag", "graph") for r in row[mode]["answer"])
                self.assertTrue(all(p["published_at"] <= row["as_of"] for p in refs))
                self.assertTrue(all(p["url"].endswith("#page=" + str(p["page"])) for p in refs))
        early = self.proof["financial"]["F04"]["graph"]
        self.assertEqual(early["period_unavailable"], ["002156.SZ", "688362.SH"])
        self.assertTrue(set(early["period_unavailable"]).isdisjoint(early["ranked_symbols"]))

    def test_delta_and_selection(self):
        agg = self.proof["matched_sensitivity"]
        self.assertEqual(agg["pages"], {"graph": 65, "bm25": 118})
        self.assertEqual(agg["leave_one_out"]["F02"], {"graph": 56, "bm25": 84})
        self.assertNotIn("F08", agg["matched"])
        gen = self.proof["generative"]
        self.assertEqual(gen["T01"]["union"]["added_symbols"], ["300570.SZ"])
        self.assertEqual(gen["T11"]["union"]["missing"], ["603912.SH"])
        self.assertEqual(sum(c["union"]["complete"] for c in gen.values()), 11)
        for c in gen.values():
            self.assertTrue(set(r["symbol"] for r in c["rag"]["answer"]) <= set(c["union"]["ranked_symbols"]))

    def test_tamper(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "receipt.json"
            file.write_text("{}", encoding="utf8")
            self.assertRaises(ValueError, load, file, "00" * 32)
        doc = {"symbol": "A", "published_at": "2024-02-01", "available_at": "2024-02-01", "pages": 4}
        self.assertRaises(ValueError, receipt, doc, "A", 1, "2024-01-31")
        self.assertRaises(ValueError, receipt, doc, "A", 5, "2024-02-01")


if __name__ == "__main__":
    unittest.main()
