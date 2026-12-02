import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from extract_filing_financials import statement_facts
from filing_financials import FILE, SCHEMA_VERSION, filing_financials


class FilingFinancialsTests(unittest.TestCase):
    def test_original_rows_are_scaled_and_parent_only_table_is_excluded(self):
        # These layouts occur in the archive: a row across three lines and a
        # continuation attached to the preceding-period amount.
        pages = [(41, """3、合并利润表
单位：千元 币种：人民币
项目                 附注       2026 年半年度         2025 年半年度
其中：营业收入       七、61          12,345              10,000
研发费用                  6                225
三、营业利润（亏损以“－”号填
1,234               1,025列）
1.归属于母公司股东的净利      (255)                358
润（净亏损以“－”号填列）
4、母公司利润表
单位：千元 币种：人民币
项目                            2026 年半年度         2025 年半年度
营业收入                         1,000               1,020
研发费用                            30                  23""")]
        headings, rows = statement_facts(pages, date(2026, 6, 30))
        self.assertEqual(headings["income"]["unit"], "千元")
        self.assertEqual(rows["revenue"]["amount_cny"], "12345000.00")
        self.assertEqual(rows["parent_net_profit"]["amount_cny"], "-255000.00")
        self.assertEqual(rows["operating_profit"]["comparator_cny"], "1025000.00")
        self.assertIn("\n", rows["operating_profit"]["quote"])
        self.assertNotIn("research_expense", rows)

    def test_mismatched_columns_and_explicit_foreign_currency_are_skipped(self):
        for headers in ("单位：元\n项目  2025年半年度  2024年半年度", "单位：元 币种：美元\n项目  本期发生额  上期发生额"):
            pages = [(52, f"合并利润表\n{headers}\n营业收入  2,000.30  1,252.00")]
            self.assertEqual(statement_facts(pages, date(2026, 6, 30)), ({}, {}))

    def test_reports_are_visible_on_publication_and_later_versions_are_dated(self):
        base = {"symbol": "603893.SH", "period_end": "2026-06-30", "url": "https://example.com/report.pdf",
                "statements": {"income": {"unit": "元", "unit_page": 41, "unit_quote": "单位：元",
                                          "column_page": 41, "column_quote": "项目  本期金额  上期金额"}},
                "values": {"revenue": {"page": 42, "quote": "营业收入  2,000.30  1,252.00", "amount_cny": "2000.30"}}}
        initial = {**base, "available_at": "2026-08-18", "source_id": "a"}
        revision = {**base, "available_at": "2026-09-15", "source_id": "b"}
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            self.assertFalse(filing_financials(data, "603893.SH", "2026-08-17", 1, latest="2026-10-01")["archive_available"])
            path = data / FILE
            path.parent.mkdir()
            path.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "reports": [revision, initial]}), encoding="utf-8")
            before, same, corrected = (filing_financials(data, "603893.sh", day, 1, latest="2026-10-01")
                                       for day in ("2026-08-17", "2026-08-18", "2026-09-15"))
            self.assertEqual(before["reports"], [])
            self.assertEqual(same["reports"][0]["source_id"], "a")
            self.assertEqual(same["reports"][0]["values"][0]["url"], "https://example.com/report.pdf#page=42")
            self.assertEqual(corrected["reports"][0]["source_id"], "b")
            with self.assertRaises(ValueError):
                filing_financials(data, "603893.SH", "2026-10-02", 1, latest="2026-10-01")


if __name__ == "__main__":
    unittest.main()
