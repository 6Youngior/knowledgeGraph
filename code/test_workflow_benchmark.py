import unittest

from workflow_benchmark import apply_citation_review, citations_to_review, quality_matched_costs, score_case


class WorkflowScoringTests(unittest.TestCase):
    def test_complete_needs_exact_numeric_order_and_an_eligible_quote(self):
        task = {"candidates": [{"symbol": "A", "expected": True}, {"symbol": "B", "expected": True}]}
        packet = {"first_date": "2024-06-21", "last_date": "2024-06-28",
                  "candidates": [{"symbol": "A", "closes": [10, 11]}, {"symbol": "B", "closes": [8, 7]}]}
        archive = {sid: {"meta": {"symbol": sid, "title": sid, "available_at": "2024-06-01",
                                 "published_at": "2024-06-01", "url": "https://example.com/snapshot.pdf"},
                         "pages": {"2": f"{sid} 主营业务为芯片封装测试"}}
                   for sid in ("A", "B")}
        rows = [
            {"symbol": sid, "change_pct": pct, "source_id": sid, "page": 2, "quote": f"{sid} 主营业务为芯片封装测试"}
            for sid, pct in [("A", 10), ("B", -12.5)]
        ]
        answer = {"start_date": "2024-06-21", "end_date": "2024-06-28", "ranked": rows}
        self.assertTrue(score_case(task, packet, answer, archive)["complete"])
        self.assertFalse(score_case(task, packet, {**answer, "ranked": list(reversed(rows))}, archive)["complete"])
        self.assertFalse(score_case(task, packet, answer, {"A": archive["A"]})["complete"])
        result = score_case(task, packet, {**answer, "ranked": [{**rows[0], "change_pct": 9.95}, rows[1]]}, archive)
        self.assertTrue(result["set_match"])
        self.assertFalse(result["complete"])

    def test_costs_require_both_arms_to_complete_every_question(self):
        day = "2026-09-30"
        batches = [{"as_of": day, "cases": ["A", "B"]}]
        cases = {key: {"results": {mode: {"complete": True} for mode in ("codex", "guided")}} for key in ("A", "B")}
        runs = [{"as_of": day, "mode": mode, "model": "same", "cli": "same", "elapsed_ms": elapsed,
                 "tools": [], "usage": {"input_tokens": 12, "cached_input_tokens": 4}}
                for mode, elapsed in [("codex", 100), ("guided", 1)]]
        self.assertIn("costs", quality_matched_costs(batches, cases, runs)[0])
        cases["B"]["results"]["guided"]["complete"] = False
        result = quality_matched_costs(batches, cases, runs)[0]
        self.assertNotIn("costs", result)
        self.assertEqual(result["complete"], {"codex": 2, "guided": 1})

    def test_real_quote_about_future_development_does_not_pass_business_review(self):
        row = {"symbol": "A", "source_id": "r", "page": 3, "quote": "公司正在规划研制新型光芯片",
               "citation_verified": True, "evidence": {"title": "年报"}}
        case = {"as_of": "2026-09-30", "business": "光芯片", "definition": "已有量产光芯片",
                "results": {mode: {"complete": True, "rows": [dict(row)]} for mode in ("codex", "guided")}}
        cases = {"A": case}
        queue = citations_to_review(cases)
        self.assertEqual(len(queue), 1)
        self.assertNotIn("mode", next(iter(queue.values())))
        with self.assertRaises(ValueError):
            apply_citation_review(cases, queue, {})
        apply_citation_review(cases, queue, dict.fromkeys(queue, False))
        for result in case["results"].values():
            self.assertFalse(result["complete"])
            self.assertFalse(result["rows"][0]["citation_supports_business"])


if __name__ == "__main__":
    unittest.main()
