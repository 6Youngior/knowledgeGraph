"""Local exchange fixtures, no live HTTP calls."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from capture_shadow_quotes import capture
from shadow_inputs import pack, source_url


class CaptureTests(unittest.TestCase):
    def test_exchange_columns_and_raw_hash(self):
        rows = [f"2026-11-{d:02d}" for d in range(1, 22)]
        history = {"calendar": rows[:12], "series": {"000034.SZ": [], "600584.SH": []}}
        history["calendar"] = [f"2026-10-{i:02d}" for i in range(24, 32)] + history["calendar"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for symbol in history["series"]:
                if symbol.endswith(".SH"):
                    sample = {"code": symbol[:6], "kline": [
                        [int(d.replace("-", "")), 8, 12, 6, 10, 120, 1200] for d in rows]}
                else:
                    sample = {"code": "0", "data": {"code": symbol[:6], "picupdata": [
                        [d, "8", "11", "6", "12", "0", "0", 120, 1200] for d in rows]}}
                raw = json.dumps(sample).encode()
                response = BytesIO(raw)
                response.geturl = lambda: source_url(symbol, 200)
                response.headers = {}
                response.status = 200
                self.assertEqual(capture(root, symbol, opener=Mock(open=Mock(return_value=response))), 21)
                self.assertEqual(hashlib.sha256((root / symbol).read_bytes()).hexdigest(),
                                 json.loads((root / (symbol + ".receipt")).read_bytes())["sha256"])
            snapshot = pack(root, ["2026-11-13"], history)
            self.assertEqual(snapshot["series"]["000034.SZ"]["bars"][-1], 11)
            self.assertEqual(snapshot["series"]["600584.SH"]["bars"][-1], 10)
            (root / "600584.SH").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "source hash"):
                pack(root, ["2026-11-13"], history)

    def test_no_redirect(self):
        response = BytesIO(b"{}")
        response.geturl = lambda: "https://example.invalid"
        response.status = 200
        with self.assertRaisesRegex(ValueError, "unexpected exchange response"):
            capture(None, "600584.SH", opener=Mock(open=Mock(return_value=response)))


if __name__ == "__main__":
    unittest.main()
