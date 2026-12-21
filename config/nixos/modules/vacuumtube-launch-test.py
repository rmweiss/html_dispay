"""Launcher smoke tests with mocked Sway and temporary socket inode fixtures.

Run with python3; requires bash and jq, not a graphical session.
"""
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest


LAUNCHER = Path(__file__).with_name("vacuumtube-launch.sh")
RULE = 'assign [app_id="^rocks[.]shy[.]VacuumTube$"] workspace number 2'


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runtime = self.root / "run"
        self.runtime.mkdir()
        (self.runtime / "pulse").mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name in ("sway-ipc.1001.123.sock", "wayland-1", "bus", "pulse/native"):
            self.make_socket(name)
        self.script("sleep", "exit 0")
        self.script("swaymsg", """case "$*" in
            *get_version*) echo '{}' ;;
            *get_config*) printf '%s\n' "$MOCK_CONFIG" ;;
            *get_tree*) printf '%s\n' "$MOCK_TREE" ;;
            *) exit 1 ;;
        esac""")
        self.script("VacuumTube", """printf '%s\n' "$WAYLAND_DISPLAY" "$SWAYSOCK" "$DBUS_SESSION_BUS_ADDRESS" "$PULSE_SERVER" "$VACUUMTUBE_DIAL_PORT" "$@" > "$RESULT" """)
        self.result = self.root / "result"
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": str(self.runtime),
            "VACUUMTUBE_BINARY": str(self.bin / "VacuumTube"),
            "VACUUMTUBE_PROFILE_DIR": str(self.root / "profile dir"),
            "VACUUMTUBE_WORKSPACE": "2",
            "VACUUMTUBE_DIAL_PORT": "18100",
            "MOCK_CONFIG": json.dumps({"config": RULE}),
            "MOCK_TREE": json.dumps({"nodes": [{"window_properties": {"class": "Chromium-browser"}}]}),
            "RESULT": str(self.result),
        }

    def make_socket(self, name):
        os.mknod(self.runtime / name, stat.S_IFSOCK | 0o600)

    def script(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    def run_launcher(self):
        return subprocess.run(
            ["bash", "-euo", "pipefail", str(LAUNCHER)],
            env=self.env, text=True, capture_output=True, timeout=30,
        )

    def test_ready(self):
        result = self.run_launcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.result.read_text().splitlines(), [
            "wayland-1", str(self.runtime / "sway-ipc.1001.123.sock"),
            f"unix:path={self.runtime}/bus", f"unix:{self.runtime}/pulse/native",
            "18100", "--ozone-platform=wayland",
            f"--portable={self.root}/profile dir", "--fullscreen",
        ])
        self.assertEqual((self.root / "profile dir").stat().st_mode & 0o777, 0o700)

    def test_waits_for_workspace_rule(self):
        self.env["MOCK_CONFIG"] = json.dumps({"config": ""})
        result = self.run_launcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Reload Sway", result.stderr)
        self.assertFalse(self.result.exists())

    def test_refuses_existing_window(self):
        self.env["MOCK_TREE"] = json.dumps({"nodes": [
            {"window_properties": {"class": "Chromium-browser"}},
            {"app_id": "rocks.shy.VacuumTube"},
        ]})
        result = self.run_launcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stop the manual instance", result.stderr)
        self.assertFalse(self.result.exists())

    def test_refuses_ambiguous_wayland(self):
        self.make_socket("wayland-2")
        result = self.run_launcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.result.exists())


if __name__ == "__main__":
    unittest.main()
