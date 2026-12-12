import json
import tempfile
import unittest
from pathlib import Path

from check_demo_install import ARCHIVE, ASSET, RESEARCH, ROOT, check_archive


class StartCheckTests(unittest.TestCase):
    def test_released_snapshot_companions_match(self):
        date, errors = check_archive(ROOT)
        self.assertEqual(errors, [])
        self.assertIsNotNone(date)

    def test_rejects_mixed_and_missing_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (*ARCHIVE, *ASSET, *RESEARCH):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"build_id": "one", "market_as_of": "2026-11-12", "horizon": 5}))
            self.assertEqual(check_archive(root), ("2026-11-12", []))
            (root / ARCHIVE[-1]).write_text(json.dumps({"build_id": "wrong", "market_as_of": "2026-11-12", "horizon": 5}))
            self.assertIn("do not match", " ".join(check_archive(root)[1]))
            (root / ARCHIVE[-1]).unlink()
            self.assertIn(ARCHIVE[-1], " ".join(check_archive(root)[1]))


if __name__ == "__main__":
    unittest.main()
