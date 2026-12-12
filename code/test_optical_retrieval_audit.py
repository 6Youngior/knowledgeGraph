import json
import unittest

from optical_retrieval_audit import (AS_OF, DATA, OUT, SYMBOLS, assembly_probe, filings, rank,
                                     select, summarize)


class OpticalRetrievalTests(unittest.TestCase):
    def test_issuer_and_both_date_gates(self):
        base = dict(symbol=SYMBOLS[0], title="2025年年度报告", complete=True,
                    version_status="original_filing", published_at=AS_OF, available_at=AS_OF)
        ignored = [{"symbol": "OTHER"}, {"published_at": "2026-04-26"},
                   {"available_at": "2026-04-26"}, {"version_status": "amended"},
                   {"title": "2025年年度报告摘要"}, {"complete": False}]
        self.assertEqual(select([base] + [dict(base, **k) for k in ignored], AS_OF), {SYMBOLS[0]: base})
        with self.assertRaises(ValueError):
            select([base, base], AS_OF)

    def test_rank_is_content_only_and_stable(self):
        good = "公司主营业务是光通信收发模块的研发生产销售"
        self.assertEqual(rank(["行业光模块发展", good, good, "营业收入"]), [2, 3, 1])
        self.assertEqual(rank(["", "营业收入"]), [])
        self.assertEqual(rank(["公司主要产品是激光器芯片", ""]), [1])

    def test_assembly_is_a_distinct_mention_probe(self):
        self.assertEqual(assembly_probe(["光电先进封装制造服务商", "光模块配套产品",
                                         "提供光模 块代工服务", "光模块 ODM"]), [3, 4])

    def test_unknown_and_stop_cost(self):
        rows = [{"top": [{"role": "unknown"}, {"role": "chip"}]}, {"top": []}]
        summary = summarize(rows, 2)
        self.assertEqual(summary["page_precision"], 0.5)
        self.assertEqual(summary["unknown_issuers"], 1)
        self.assertEqual(summary["pages_until_support_or_cap"], 2)
        self.assertIsNone(summarize([rows[1]], 3)["page_precision"])

    def test_frozen_report_matches_catalogue_and_judgments(self):
        docs = filings([json.loads(s) for s in (DATA / "corpus/documents.jsonl").read_text(
            encoding="utf-8").splitlines() if s.strip()])
        result = json.loads((OUT / "result.json").read_text(encoding="utf-8"))
        labels = json.loads((OUT / "judgments.json").read_text(encoding="utf-8"))
        annual = result["annual"]
        self.assertEqual([d["id"] for d in docs[:-1]], [r["id"] for r in annual])
        self.assertEqual(sum(d["pages"] for d in docs[:-1]), result["annual_pages"])
        self.assertEqual(result["summary"], [summarize(annual, k) for k in (1, 2, 3)])
        for row in annual:
            self.assertEqual(len(row["top"]), 3)
            self.assertEqual({str(p["page"]): {"role": p["role"], "reason": p["reason"]}
                              for p in row["top"]}, labels[row["id"]])
        probe = result["post_hoc_assembly_probe_excluded_from_summary"]
        self.assertEqual(probe[-1]["id"], docs[-1]["id"])
        self.assertGreater(probe[-1]["available_at"], AS_OF)


if __name__ == "__main__":
    unittest.main()
