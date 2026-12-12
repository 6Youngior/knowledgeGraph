import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import course_release as release


class CourseReleaseCLITests(unittest.TestCase):
    def test_source_zip_explains_missing_experiment_archive(self):
        with tempfile.TemporaryDirectory() as path, patch.object(release, "ROOT", Path(path)):
            for command, expected in (("verify", "源码 ZIP"), ("verify-tools", "财报逐页文本")):
                err = io.StringIO()
                with self.subTest(command=command), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                    release.main([command])
                self.assertEqual(stop.exception.code, 1)
                self.assertIn(expected, err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())

    def test_mcp_requirements_separate_from_demo_dependencies(self):
        with tempfile.TemporaryDirectory() as path, patch.object(release, "ROOT", Path(path)):
            directory = Path(path) / release.CORPUS / "reports"
            directory.mkdir(parents=True)
            (directory / "documents.jsonl").write_text("{}\n", encoding="utf-8")
            err = io.StringIO()
            missing = ModuleNotFoundError("No module named 'mcp'", name="mcp")
            with patch.object(release, "verify_tools", AsyncMock(side_effect=missing)), contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit) as stop:
                    release.main(["verify-tools"])
            self.assertEqual(stop.exception.code, 1)
            self.assertIn("code/requirements-agent.txt", err.getvalue())
