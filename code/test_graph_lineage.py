"""Integrity checks around the frozen course overlay, independent of newer sector work."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from final_graph import peer_graph_payload
from graph_lineage import ROOT, PINS, audit, reconcile, trace, validate_row

DATA = ROOT / "data"


class LineageTests(unittest.TestCase):
    def test_metadata_is_not_a_pdf_check(self):
        summary = audit(DATA, include_refresh=False)
        stats = summary["stats"]
        self.assertEqual((stats["dated_observations"], stats["used_reports"],
                          stats["distinct_relationships"]), (391, 256, 73))
        self.assertEqual(stats["observations_by_year"]["2026"], 98)
        self.assertEqual(stats["observations_by_rule"]["reviewed_original_filing"], 55)
        self.assertEqual(sum(summary["periods"].values()), 256)
        self.assertIsNone(summary["pdf_checks"])
        self.assertRaises(ValueError, audit, DATA, None, True)
        with TemporaryDirectory() as tmp:
            missing = audit(DATA, Path(tmp), include_refresh=False)["pdf_checks"]
            self.assertEqual((missing["missing_reports"], missing["verified_quotes"]), (256, 0))
            self.assertRaises(ValueError, audit, DATA, Path(tmp), True)

    def test_trace_does_not_disclose_later_report(self):
        pair = ["300499.SZ", "603019.SH"]
        before = trace(DATA, "2026-08-25", pair, "liquid-cooling")
        after = trace(DATA, "2026-08-26", pair, "liquid-cooling")
        self.assertFalse(before["all_supported"])
        self.assertTrue(after["all_supported"])
        self.assertEqual(before["issuers"][1]["history"][0]["status"], "expired")
        self.assertNotIn("1225507613.PDF", json.dumps(before))
        self.assertEqual([r["history"][0]["page"] for r in after["issuers"]], [11, 8])
        self.assertEqual(after["issuers"][0]["history"][1]["status"], "superseded")
        self.assertEqual(after["issuers"][1]["history"][0]["period_end"], "2026-06-30")
        self.assertRaises(ValueError, trace, DATA, "2026-08-26", pair, "unknown")

    def test_standalone_overlay_not_visible_before_disclosure(self):
        for day, expected in [("2026-08-18", False), ("2026-08-19", True)]:
            obj = trace(DATA, day, ["300394.SZ"], "transceiver")
            self.assertEqual(obj["all_supported"], expected)
            self.assertEqual(len(obj["issuers"][0]["history"]), int(expected))

    def test_overlay_tampering_and_windows_checkout(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            directory = data / "final_graph"
            directory.mkdir()
            (data / "corpus").mkdir()
            for source in [DATA / "final_graph" / name for name in PINS] + [DATA / "corpus/documents.jsonl"]:
                (data / source.relative_to(DATA)).write_bytes(
                    source.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertEqual(audit(DATA, include_refresh=False), audit(data))
            path = directory / "peer_disclosures.json"
            raw = path.read_bytes()
            for field, value in [("page", 56), ("url", "https://example.org/"), ("quote", "无来源新引文")]:
                update = json.loads(raw)
                update["observations"][0][field] = value
                path.write_text(json.dumps(update, ensure_ascii=False), encoding="utf-8")
                self.assertRaises(ValueError, peer_graph_payload, data)
            path.unlink()
            self.assertEqual(peer_graph_payload(data)["stats"]["dated_observations"], 390)
            (directory / "research_graph.json").unlink()
            self.assertEqual(peer_graph_payload(data)["stats"]["dated_observations"], 336)

    @unittest.skipUnless((DATA / "final_graph/industry_refresh.json").is_file(), "optional update")
    def test_refresh_is_separate_and_dated(self):
        updated = audit(DATA)
        old = audit(DATA, include_refresh=False)
        delta = json.loads((DATA / "final_graph/industry_refresh.json").read_bytes())
        self.assertEqual(updated["layers"]["industry_refresh"], len(delta["observations"]))
        self.assertEqual(old["layers"]["industry_refresh"], 0)
        self.assertEqual(updated["stats"]["used_reports"], 256 + len(delta["reports"]))
        pair = ["000034.SZ", "601138.SH"]
        self.assertFalse(trace(DATA, "2026-08-28", pair, "ai-server")["all_supported"])
        self.assertTrue(trace(DATA, "2026-08-29", pair, "ai-server")["all_supported"])

    def test_structurally_invalid_citation(self):
        history, graph, docs = reconcile(DATA)
        row = graph["observations"][-1]
        source = history.reports[row["source_id"]]
        doc = docs[row["source_id"]]
        for changed in ({"symbol": "000000.SZ"}, {"available_at": "2021-01-01"},
                        {"page": 0}, {"page": True}, {"page": doc["pages"] + 1},
                        {"url": source["url"] + "#page=99"}, {"quote": ""}):
            self.assertRaises(ValueError, validate_row, {**row, **changed}, source, doc)
        self.assertRaises(ValueError, validate_row, row, source, {**doc, "text_sha256": "0" * 64})


if __name__ == "__main__":
    unittest.main()
