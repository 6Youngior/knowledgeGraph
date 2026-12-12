"""Run the real PowerShell launcher against tiny offline stand-ins for its two entry points."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SHELL = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(SHELL, "PowerShell is required for launcher checks")
class LauncherTests(unittest.TestCase):
    def test_launch_does_not_change_callers_directory_or_port(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "复旦 演示"
            (root / "code").mkdir(parents=True)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "start.ps1", root / "start.ps1")
            (root / "code/check_demo_install.py").write_text(
                "import sys\nif sys.argv[-1] == '17116': sys.exit(9)\n"
                "assert sys.argv[1:] == ['--port', '17114']\n", encoding="utf-8")
            (root / "code/app.py").write_text(
                "import os\nassert os.environ['FINGRAPH_PORT'] == '17114'\nprint('launched')\n",
                encoding="utf-8")
            probe = """
                $ErrorActionPreference = 'Stop'
                $before = (Get-Location).Path
                function Assert-State($code) {
                    if ($LASTEXITCODE -ne $code) { throw "Unexpected exit: $LASTEXITCODE" }
                    if ((Get-Location).Path -ne $before) { throw 'Working directory changed' }
                    if ($env:FINGRAPH_PORT -ne '17115') { throw 'Port override leaked' }
                }
                & $env:TEST_SCRIPT -Python $env:TEST_PYTHON -Port 17114 -Check
                Assert-State 0
                & $env:TEST_SCRIPT -Python $env:TEST_PYTHON -Port 17116
                Assert-State 9
                function FakePython {
                    if ($args[0] -eq '-c') { $global:LASTEXITCODE = 0 }
                    elseif ($args[0] -eq '-m') { $global:LASTEXITCODE = 8 }
                    else { throw 'Unexpected install step' }
                }
                & $env:TEST_SCRIPT -Python FakePython -Setup
                Assert-State 8
                & $env:TEST_SCRIPT -Python $env:TEST_PYTHON -Port 17114
                Assert-State 0
                Remove-Item Env:FINGRAPH_PORT
                & $env:TEST_SCRIPT -Python $env:TEST_PYTHON -Port 17114
                if ($LASTEXITCODE -ne 0 -or (Test-Path Env:FINGRAPH_PORT)) { throw 'Unexpected port' }
            """
            env = dict(os.environ, TEST_SCRIPT=os.path.join(".", root.name, "start.ps1"),
                       TEST_PYTHON=sys.executable, FINGRAPH_PORT="17115")
            result = subprocess.run([SHELL, "-NoProfile", "-NonInteractive", "-Command", probe],
                                    env=env, cwd=directory, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.count(b"launched"), 2)


if __name__ == "__main__":
    unittest.main()
