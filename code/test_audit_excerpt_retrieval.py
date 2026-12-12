import json
import unittest

from audit_excerpt_retrieval import FILE, METHODS, build, page_pool, ranked_pages


def observation(day, number, label, symbol="A"):
    return {"available_at": day, "symbol": symbol, "source_id": "x", "page": number,
            "quote": "主要业务是通用处理器的销售", "category_id": label}


class RetrievalTests(unittest.TestCase):
    def test_dedupe_and_calendar_filter_before_ranking(self):
        rows = [observation("2024-01-01", 1, "cpu"), observation("2024-01-01", 1, "server"),
                observation("2024-01-02", 2, "cpu"), observation("2020-01-01", 3, "cpu"),
                observation("2024-01-01", 4, "cpu", symbol="B")]
        pool = page_pool(rows, "2024-01-01", {"A"})
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool["A", "x", 1]["categories"], {"cpu", "server"})
        lists = ranked_pages(rows, "2024-01-01", {"A"}, "cpu", "通用处理器")
        for method in METHODS:
            self.assertEqual(lists[method], [("A", "x", 1)])
        self.assertEqual(ranked_pages([], "2024-01-01", {"A"}, "cpu", "CPU"),
                         {k: [] for k in METHODS})

    def test_label_blind_lexical_rankers(self):
        rows = [observation("2024-01-01", 1, "server"), observation("2024-01-01", 2, "cpu")]
        a = ranked_pages(rows, "2024-01-01", {"A"}, "cpu", "通用处理器")
        b = ranked_pages([{**r, "category_id": "server"} for r in rows], "2024-01-01", {"A"}, "cpu", "通用处理器")
        for method in METHODS[:2]:
            self.assertEqual(a[method], b[method])
        self.assertNotEqual(a["graph_first"], b["graph_first"])

    def test_frozen_scores(self):
        report = build()
        self.assertEqual(report, json.loads(FILE.read_bytes()))
        total = report["overall"]
        self.assertEqual((total["tasks"], total["gold_pages"], total["available_gold_pages"]), (30, 85, 29))
        for m in METHODS:
            self.assertEqual([v["pages_shown"] for v in total["methods"][m]], [30, 90, 147, 263])
            for case in report["cases"]:
                self.assertEqual(len(case["ranks"][m]), case["available_gold_pages"])
        self.assertEqual([total["methods"][m][2]["hits"] for m in METHODS], [20, 22, 28])
        self.assertEqual([total["methods"][m][3]["hits"] for m in METHODS], [28, 29, 28])


if __name__ == "__main__":
    unittest.main()
