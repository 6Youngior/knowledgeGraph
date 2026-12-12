"""Verify fixed F02 scope and cost receipts offline; raw source checks require user-held PDFs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from audit_f02_replay import DATA, FILE, PINS, PROOF, Book, Visits, build, fixed_scope, page_keys, scope, sha


class FixedTableTest(unittest.TestCase):
    def test_pinned_scope(self):
        query, all_reports, _ = scope(DATA)
        self.assertEqual(len(all_reports), 20)
        self.assertEqual(sum(r["pages"] for _, r in all_reports.values()), 3720)
        self.assertEqual(len(query["candidates"]), 5)
        self.assertTrue(all(set(r) == {"symbol"} for r in query["candidates"]))
        _, fixed, _ = fixed_scope(DATA)
        self.assertEqual(len(fixed), 6)
        self.assertTrue(fixed.keys() <= all_reports.keys())
        self.assertTrue(all(r["available_at"] <= query["as_of"] for _, r in fixed.values()))

    def test_fail_before_lookup(self):
        _, fixed, _ = fixed_scope(DATA)
        with TemporaryDirectory() as d, patch("audit_f02_replay.raw_report_reader") as finder:
            files = [Path(d) / (r["pdf_sha256"] + ".pdf") for _, r in fixed.values()]
            for f in files[:-1]:
                f.touch()
            with self.assertRaisesRegex(ValueError, "missing 1"):
                build(Path(d))
            files[-1].touch()
            with self.assertRaisesRegex(ValueError, "wrong PDF"):
                build(Path(d))
            finder.assert_not_called()

    def test_tracking(self):
        book = Book({1: "contents", 2: "income"})
        self.assertEqual(book[2], "income")
        self.assertEqual(book.walked, [])
        self.assertEqual(list(book.items()), [(1, "contents"), (2, "income")])
        self.assertEqual(book.walked, [1, 2])
        inspected = Visits()
        inspected.update([("a", 1), ("a", 1), ("b", 1)])
        self.assertEqual(len(inspected.order), 3)
        self.assertEqual(len(inspected), 2)

    def test_receipt_reconciles(self):
        case, fixed, _ = fixed_scope(DATA)
        record = json.loads((DATA / FILE).read_bytes())
        self.assertEqual(record["kind"], "conditional_retrospective_no_bm25")
        self.assertEqual(record["verified_reports"], sorted(fixed))
        self.assertEqual(record["answer_sha256"], PROOF)
        self.assertEqual(record["lookup_code"], PINS)
        for name, expected in PINS.items():
            self.assertEqual(sha(Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")), expected)
        self.assertIsNone(case["bm25"]["pages"])
        self.assertEqual(case["bm25"]["pages_examined"], 34)
        cited = {(p["source_id"], p["page"]) for p in case["graph"]["pages"]}
        self.assertEqual(record["both_cited"], page_keys(sorted(cited)))
        extra = set()
        for row, ref in zip(record["ranked"], case["graph"]["ranked"], strict=True):
            for key in ("symbol", "parent_margin_pct", "statement_source_id"):
                self.assertEqual(row[key], ref[key])
            sid = row["statement_source_id"]
            self.assertEqual(row["title_walk_pages"], fixed[sid][1]["pages"])
            extra.update((sid, p) for p in row["statement_inspection_sequence"])
        self.assertEqual(record["raw_only_extra"], page_keys(sorted(extra - cited)))
        self.assertEqual(sorted(p for sid, p in extra - cited), [47, 49, 63])
        self.assertEqual(record["raw_title_walk_pages"], sum(r["title_walk_pages"] for r in record["ranked"]))
        self.assertEqual(record["raw_title_walk_pages"], 458)
        self.assertEqual((record["indexed_examined"], record["raw_examined"]), (len(cited), len(cited | extra)))
        self.assertEqual((len(cited), len(cited | extra)), (9, 12))


if __name__ == "__main__":
    unittest.main()
