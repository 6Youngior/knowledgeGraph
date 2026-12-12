"""The default acceptance check may not access providers or modify a user's budget."""
import contextlib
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

    def test_flag_cannot_be_abbreviated_or_bypass_existing_offline_setting(self):
        with (patch.dict(os.environ, {"FINGRAPH_OFFLINE": "1"}, clear=True),
              patch.object(smoke, "load_dotenv", return_value=False),
              patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("network")),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            with self.assertRaises(SystemExit):
                smoke.main(["--live"])
            self.assertEqual(smoke.main(["--live-model"]), 1)
