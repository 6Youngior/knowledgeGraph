import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from check_demo_install import ARCHIVE, ASSET, MARKET, RESEARCH, ROOT, check_archive


class StartCheckTests(unittest.TestCase):
    def snapshot(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for name in (*ASSET, *RESEARCH, *ARCHIVE):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if name not in ARCHIVE:
                path.write_bytes(b"fixture")
                continue
            doc = {"build_id": "one", "market_as_of": "2026-11-12", "horizon": 5,
                   "schema_version": "fingraph-forecast-v1", "dates": {"2026-11-10": {}}}
            if path.name == "outcomes.json":
                doc["schema_version"] = "fingraph-forecast-outcomes-v1"
            if path.name == "history.json":
                doc.update(calendar=["2026-11-10"], series={"A": []})
            path.write_text(json.dumps(doc), encoding="utf-8")
        for name in MARKET:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / name).read_bytes())
        return root

    def test_released_snapshot_companions_match(self):
        date, errors = check_archive(ROOT)
        self.assertEqual(errors, [])
        self.assertIsNotNone(date)

    def test_asset_list_covers_page_and_stylesheet_fonts(self):
        entries = {"site/index.html", "site/chat.html", "site/watchlist.html"}
        page = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in entries)
        styles = re.findall(r'/static/([\w./-]+\.css)', page)
        for style in styles:
            page += (ROOT / "site" / style).read_text(encoding="utf-8")
        refs = re.findall(r'/static/([\w./-]+\.(?:js|css|woff2))', page)
        self.assertEqual(set(ASSET), entries | {"site/" + ref for ref in refs})

    def test_market_files_and_deferred_funding_are_checked_without_optional_caches(self):
        root = self.snapshot()
        self.assertFalse((root / "data/daily").exists())
        self.assertFalse((root / "data/runtime").exists())
        self.assertEqual(check_archive(root), ("2026-11-12", []))
        (root / "data/chain_evidence.json").write_bytes(b"[")
        path = root / "data/capital_history.json"
        history = json.loads(path.read_bytes())
        history["south"]["series"] = {}
        path.write_text(json.dumps(history), encoding="utf-8")
        errors = check_archive(root)[1]
        self.assertEqual(len(errors), 2)
        for name in ("chain_evidence.json", "capital_history.json"):
            self.assertIn(name, " ".join(errors))

    def test_rejects_mixed_and_missing_release(self):
        root = self.snapshot()
        self.assertEqual(check_archive(root), ("2026-11-12", []))
        path = root / ARCHIVE[-1]
        doc = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(doc, build_id="wrong")), encoding="utf-8")
        self.assertIn("do not match", " ".join(check_archive(root)[1]))
        path.unlink()
        self.assertIn(ARCHIVE[-1], " ".join(check_archive(root)[1]))

    def test_rejects_invalid_archive_shapes(self):
        root = self.snapshot()
        path = root / ARCHIVE[1]
        doc = json.loads(path.read_bytes())
        for value in (None, [], 1, "text", {}, dict(doc, calendar=[]), dict(doc, series=[]),
                      dict(doc, series={"A": [float("nan")]}),
                      dict(doc, market_as_of="2026-02-30"), dict(doc, schema_version="unknown")):
            with self.subTest(value=value):
                path.write_text(json.dumps(value), encoding="utf-8")
                day, errors = check_archive(root)
                self.assertIsNone(day)
                self.assertIn(ARCHIVE[1], " ".join(errors))

    def test_cli_detects_unloadable_dependency_and_missing_zone_database(self):
        root = self.snapshot()
        script = root / "code/check_demo_install.py"
        script.parent.mkdir(exist_ok=True)
        script.write_bytes((ROOT / "code/check_demo_install.py").read_bytes())
        # Simulate both a partial install and a host without system or packaged IANA data.
        (script.parent / "fastapi.py").write_text("import missing_fixture_dependency\n", encoding="utf-8")
        (script.parent / "tzdata").mkdir()
        (script.parent / "tzdata/__init__.py").touch()
        result = subprocess.run([sys.executable, str(script)], env=dict(os.environ, PYTHONTZPATH=""),
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        for detail in ("fastapi", "missing_fixture_dependency", "Asia/Shanghai", "Asia/Hong_Kong",
                       "tzdata", "-Setup -Check"):
            self.assertIn(detail, result.stderr)

    def test_cli_reports_all_broken_files_without_traceback(self):
        root = self.snapshot()
        script = root / "code/check_demo_install.py"
        script.parent.mkdir(exist_ok=True)
        script.write_bytes((ROOT / "code/check_demo_install.py").read_bytes())
        (root / ARCHIVE[0]).write_bytes(b"null")
        (root / ARCHIVE[1]).write_bytes(b"{")
        missing = ("site/ledger.js", "site/results.css", "site/fonts/plex-mono.woff2",
                   "data/final_graph/research_graph.json", "data/shadow_trial/public_result.json",
                   "data/final_benchmark/rag_pair_audit.json", "site/watchlist.js",
                   "site/watchlist.html", "site/watchlist.css", "data/market_directory.json",
                   "data/capital_snapshot.json")
        for name in missing:
            (root / name).unlink()
        (root / ARCHIVE[2]).write_bytes(b"")
        result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        for name in (*ARCHIVE, *missing):
            self.assertIn(name, result.stderr)


if __name__ == "__main__":
    unittest.main()
