import unittest

from final_benchmark import TextRetrieval, metrics, score


class FinalBenchmarkTests(unittest.TestCase):
    def test_retrieval_filters_future_stale_and_application_mentions(self):
        as_of = "2025-06-30"
        candidates = [{"symbol": ticker} for ticker in ("S1", "S2", "S3", "S4")]
        task = {"id": "test", "as_of": as_of, "category_id": "server", "candidates": candidates}
        companies = {row["symbol"]: {"name": row["symbol"]} for row in candidates}
        items = {
            "today": ("S1", as_of, "公司主营业务为提供通用服务器产品及配套服务。"),
            "tomorrow": ("S2", "2025-07-01", "公司主要业务包括通用服务器和网络设备。"),
            "stale": ("S3", "2023-06-30", "公司主要业务包括通用服务器和网络设备。"),
            "application": ("S4", as_of, "公司提供应用于服务器和工作站的高端处理器。"),
        }
        reports = {name: (None, {"id": name, "symbol": symbol, "available_at": available, "published_at": available,
                                  "title": name, "url": "https://static.cninfo.com.cn/report.pdf"})
                   for name, (symbol, available, _) in items.items()}
        pages = {name: {1: content} for name, (_, _, content) in items.items()}
        selected, _ = TextRetrieval(reports, pages, [task]).select(task, companies)
        self.assertEqual(set(selected), {"S1"})
        expected = {symbol: {"expected": symbol == "S1"} for symbol in companies}
        scored = metrics([score(task, selected, expected, reports, pages)])
        self.assertEqual(scored["exact_sets"], 1)
        self.assertEqual(scored["true_peers_with_verified_citations"], 1)
        self.assertEqual(scored["future_citations"], 0)

    def test_scoring_distinguishes_selected_peer_accuracy_from_citation_integrity(self):
        task = {"as_of": "2025-06-30"}
        report = {"id": "fake", "symbol": "S1", "available_at": "2025-07-01", "title": "测试公告",
                  "published_at": "2025-07-01", "url": "https://static.cninfo.com.cn/report.pdf"}
        selected = {"S1": {"source_id": "fake", "available_at": "2025-07-01", "published_at": "2025-07-01", "page": 1,
                           "quote": "原文摘录", "url": report["url"] + "#page=1"}}
        scored = metrics([score(task, selected, {"S1": {"expected": True}}, {"fake": (None, report)},
                                {"fake": {1: "原文摘录"}})])
        self.assertEqual(scored["tp"], 1)
        self.assertEqual(scored["true_peers_with_verified_citations"], 0)
        self.assertEqual(scored["future_citations"], 1)


if __name__ == "__main__":
    unittest.main()
