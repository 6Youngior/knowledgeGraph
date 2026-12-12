"""Offline contract checks for the four-case, six-issuer evidence register."""
import hashlib
import json
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from optical_event_graph import DATA, classify, events, optical_event


class OpticalEventGraphTests(unittest.TestCase):
    def test_pinned_reviewed_inputs(self):
        for file, digest in [
            ("events.json", "2d09faaba49adcdf7fcf19b13a8f60edbd0df126e5171a4f3a4e9e92e39186d4"),
            ("relations.json", "94d5734764529ffcce6feb45f63431da7d1b59c17a223cb8d9d32c6298ab489a"),
        ]:
            body = (DATA / "optical_events" / file).read_text(encoding="utf-8")
            self.assertEqual(hashlib.sha256(body.encode()).hexdigest(), digest)

    def test_shanghai_release_and_previous_session(self):
        self.assertEqual([x["published_at_shanghai"] for x in events()], [
            "2026-02-05T05:05+08:00", "2026-05-07T04:06+08:00",
            "2026-08-13T04:05+08:00", "2026-11-05T05:05+08:00"])
        for e in events():
            prior = (date.fromisoformat(e["event_date"]) - timedelta(days=1)).isoformat()
            with self.assertRaises(ValueError):
                optical_event(e["event_id"], prior)
            data = optical_event(e["event_id"], e["event_date"])
            self.assertEqual(data["prior_session"], prior)
            self.assertEqual(data["coverage"]["known"], 5)
            self.assertEqual(data["coverage"]["total"], 6)
            self.assertEqual(data["coverage"]["by_role"]["module"], 3)
            self.assertEqual(data["companies"], optical_event(e["event_id"], "2026-11-12")["companies"])
            for c in data["companies"]:
                self.assertTrue(c["evidence"])
                for ev in c["evidence"]:
                    self.assertLessEqual(ev["available_at"], prior)
                    self.assertTrue(ev["source_url"].endswith(f'#page={ev["page"]}'))
                    self.assertTrue(ev["source_id"].endswith(ev["pdf_sha256"][:24]))

    def test_contract_assembly_is_not_a_module_sale(self):
        def get(day, symbol="300394.SZ"):
            return next(c for c in classify(day) if c["symbol"] == symbol)
        self.assertEqual(get("2026-08-18")["role"], "component")
        supplier = get("2026-08-19")
        self.assertEqual(supplier["role"], "assembly")
        self.assertIn("光模块代工服务", supplier["evidence"][0]["quote"])
        mixed = get("2026-08-19", "300570.SZ")
        self.assertFalse(mixed["known"])
        self.assertIn("光模块", mixed["evidence"][1]["quote"])
        self.assertEqual(mixed["role"], "unknown")

    def test_no_backfill_and_ttl(self):
        for day in ["2024-08-21", "2030-01-01"]:
            self.assertTrue(all(c["role"] == "unknown" and not c["evidence"] for c in classify(day)))
        end = date(2026, 8, 19) + timedelta(days=550)
        self.assertEqual(classify(end)[2]["role"], "assembly")
        self.assertEqual(classify(end + timedelta(days=1))[2]["role"], "unknown")

    def test_reject_bad_clock_and_backdated_evidence_without_global_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("optical_events/events.json", "optical_events/relations.json",
                         "universe.json", "corpus/documents.jsonl"):
                (root / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(DATA / name, root / name)
            def bad(file, field, value):
                p = root / "optical_events" / file
                rows = json.loads(p.read_text(encoding="utf-8"))
                rows[0][field] = value
                p.write_text(json.dumps(rows), encoding="utf-8")
            bad("events.json", "published_at", "2026-02-04T16:05")
            with self.assertRaises(ValueError):
                events(data_dir=root)
            bad("relations.json", "available_at", "2024-08-21")
            with self.assertRaises(ValueError):
                classify("2024-08-21", data_dir=root)


if __name__ == "__main__":
    unittest.main()
