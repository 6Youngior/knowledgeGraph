from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from filing_archive import FilingArchive, filing_snapshot


class FilingArchiveTests(unittest.TestCase):
    def test_snapshot_rejects_future_pages_and_unverifiable_quotes(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory) / "prepared"
            batch.mkdir()
            rows = []
            for source_id, available_at, text in (
                ("old", "2025-01-02", "本公司提供冷板式液冷系统，并已交付客户。"),
                ("future", "2025-02-15", "公司推出了新一代液冷设备。"),
            ):
                pages_file = f"{source_id}.jsonl"
                (batch / pages_file).write_text(json.dumps({"page": 1, "text": text}), encoding="utf-8")
                rows.append({"id": source_id, "symbol": "000001.SZ", "title": source_id, "pages": 1,
                             "complete": True, "version_status": "original_filing", "available_at": available_at,
                             "published_at": available_at, "url": f"https://static.cninfo.com.cn/{source_id}.pdf",
                             "pdf_sha256": source_id, "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                             "pages_file": pages_file, "text_file": None})
            (batch / "documents.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            snapshot = FilingArchive(filing_snapshot(Path(directory), ["000001.SZ"], "2025-01-31"))

            matches = snapshot.search_filings(["000001.SZ"], ["液冷"])
            self.assertEqual([item["source_id"] for item in matches], ["old"])
            self.assertIn("已交付", snapshot.read_filing_page("old", 1)["text"])
            reference = snapshot.check_citation("000001.SZ", "old", 1, "本公司提供冷板式液冷系统")
            self.assertEqual(reference["url"], "https://static.cninfo.com.cn/old.pdf#page=1")
            for symbol, source_id, quote in (
                ("000002.SZ", "old", "本公司提供冷板式液冷系统"),
                ("000001.SZ", "future", "公司推出了新一代液冷设备"),
                ("000001.SZ", "old", "液冷系统仍然处在研发阶段"),
            ):
                with self.subTest(symbol=symbol, source_id=source_id, quote=quote), self.assertRaises(ValueError):
                    snapshot.check_citation(symbol, source_id, 1, quote)
