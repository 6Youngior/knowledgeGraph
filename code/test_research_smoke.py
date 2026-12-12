"""The default acceptance check may not access providers or modify a user's budget."""
import contextlib
from copy import deepcopy
import io
import os
import unittest
from unittest.mock import patch

import check_research_agent as smoke


class SmokeTests(unittest.TestCase):
    def test_default_ignores_provider_config_and_never_connects(self):
        env = {"FINGRAPH_WEB_CHAT": "1", "LLM_API_KEY": "sentinel", "LLM_BASE_URL": "https://provider.invalid/v1"}
        stdout = io.StringIO()
        with (patch.dict(os.environ, env), patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("network")),
              patch.object(smoke, "load_dotenv", side_effect=AssertionError("dotenv")),
              contextlib.redirect_stdout(stdout)):
            self.assertEqual(smoke.main([]), 0)
            self.assertEqual(os.environ["LLM_API_KEY"], "sentinel")
        self.assertIn("3/3", stdout.getvalue())
        self.assertIn("未验证真实模型", stdout.getvalue())
        self.assertNotIn("sentinel", stdout.getvalue())
        self.assertNotIn("offline-fixture", stdout.getvalue())
        self.assertRegex(stdout.getvalue(), r"离线模拟 6 次模型请求，按顺序的请求体字节数：(\d+, ){5}\d+。单次最高预算预留 \d+，不是实际 token 用量。")

    def test_shortlist_two_turns_offline_and_rejects_corrupt_receipts(self):
        receipts, stdout = [], io.StringIO()
        verify = smoke.verify_shortlist

        def capture(turn, result, *, live):
            self.assertFalse(live)
            verify(turn, result)
            receipts.append(result)

        with (patch.dict(os.environ, {}, clear=True),
              patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("network")),
              patch("research_chat.ForecastReplay.reveal", side_effect=AssertionError("future")),
              patch.object(smoke, "load_dotenv", side_effect=AssertionError("dotenv")),
              patch.object(smoke, "verify_shortlist", side_effect=capture),
              contextlib.redirect_stdout(stdout)):
            self.assertEqual(smoke.main(["--scenario", "shortlist"]), 0)
        self.assertIn("1/2  screen_forecast", stdout.getvalue())
        self.assertIn("2/2  compare_forecast", stdout.getvalue())
        self.assertIn("离线模拟 4 次模型请求", stdout.getvalue())
        self.assertFalse(any(name in smoke.SHORT_QUESTIONS[1] for name in smoke.NAMES))
        for turn, mutate in [
            (1, lambda r: r["research_context"].update(business="液冷")),
            (1, lambda r: r["artifacts"][0]["rows"][1].update(page=10)),
            (1, lambda r: r["evidence"][0].update(available_at="2026-10-13")),
            (2, lambda r: r["research_context"]["stocks"].reverse()),
            (2, lambda r: r["artifacts"][0]["series"][0]["values"].reverse()),
            (2, lambda r: r["artifacts"][1]["rows"][0].update(actual_pct=0)),
        ]:
            bad = deepcopy(receipts[turn - 1])
            mutate(bad)
            with self.assertRaises(smoke.CheckFailed):
                verify(turn, bad)
        with contextlib.redirect_stdout(io.StringIO()):
            for turn, result in enumerate(receipts, 1):
                with self.assertRaises(smoke.CheckFailed):
                    verify(turn, {**result, "answer": "只看海光信息"}, live=True)
                verify(turn, {**result, "answer": "、".join(smoke.NAMES[:4-turn])}, live=True)

    def test_flag_cannot_be_abbreviated_or_bypass_existing_offline_setting(self):
        with (patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1"}, clear=True),
              patch.object(smoke, "load_dotenv", return_value=False),
              patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("network")),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            with self.assertRaises(SystemExit):
                smoke.main(["--live"])
            self.assertEqual(smoke.main(["--live-model"]), 1)
            self.assertEqual(smoke.main(["--scenario", "shortlist", "--live-model"]), 1)
