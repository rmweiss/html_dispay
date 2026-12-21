"""Test the one-shot workspace workaround with mocked Sway and HTTP.
Run with python3; requires bash and jq.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import stat
import unittest

HELPER = Path(__file__).with_name("vacuumtube-initialize.sh")


class InitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.events = self.root / "events"
        self.state.write_text("1")
        self.events.write_text("")
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.sway_socket = self.runtime / "sway-ipc.1001.123.sock"
        os.mknod(self.sway_socket, stat.S_IFSOCK | 0o600)
        self.pid = os.getpid()
        self.env = {
            **os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
            "STATE": str(self.state), "EVENTS": str(self.events),
            "TARGET_PID": str(self.pid), "SCENARIO": "visible-ready",
            "VACUUMTUBE_WORKSPACE": "2", "VACUUMTUBE_DIAL_PORT": "18100",
            "XDG_RUNTIME_DIR": str(self.runtime), "SWAYSOCK": str(self.sway_socket),
        }
        self.script("sleep", "#!/bin/bash\nexit 0\n")
        self.script("curl", """#!/usr/bin/env python3
import os
from pathlib import Path
state = Path(os.environ["STATE"])
focus = state.read_text()
scenario = os.environ["SCENARIO"]
if scenario == "ready" or (scenario == "visible-ready" and focus == "2"):
    print("200", end="")
elif scenario == "no-server":
    print("000", end="")
else:
    if scenario == "user-switch" and focus == "2":
        state.write_text("3")
    print("404", end="")
""")
        self.script("swaymsg", """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state = Path(os.environ["STATE"])
events = Path(os.environ["EVENTS"])
args = " ".join(sys.argv[1:])
focus = int(state.read_text())
if "get_version" in args:
    print("{}")
elif not os.environ.get("SWAYSOCK"):
    sys.exit(1)
elif "get_workspaces" in args:
    print(json.dumps([{"num": i, "name": str(i), "focused": i == focus} for i in (1, 2, 3)]))
elif "get_tree" in args:
    pid = int(os.environ["TARGET_PID"])
    print(json.dumps({"nodes": [{"type": "workspace", "name": "2", "nodes": [
        {"app_id": "rocks.shy.VacuumTube", "pid": pid}]}]}))
elif "workspace --no-auto-back-and-forth number " in args:
    n = args.rsplit(" ", 1)[-1]
    state.write_text(n)
    with events.open("a") as f:
        f.write(n + "\\n")
    print('[{"success":true}]')
else:
    sys.exit(1)
""")

    def script(self, name, content):
        path = self.bin / name
        path.write_text(content)
        path.chmod(0o755)

    def run_helper(self, scenario, start="1", wrong_pid=False):
        self.state.write_text(start)
        self.env["SCENARIO"] = scenario
        if wrong_pid:
            self.env["TARGET_PID"] = str(self.pid + 1)
        result = subprocess.run(
            ["bash", "-euo", "pipefail", str(HELPER), str(self.pid)],
            env=self.env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_discovers_socket_after_start(self):
        self.env.pop("SWAYSOCK", None)
        self.run_helper("visible-ready")
        self.assertEqual(self.events.read_text().splitlines(), ["2", "1"])

    def test_already_ready(self):
        self.run_helper("ready")
        self.assertEqual(self.events.read_text(), "")

    def test_visible_ready_restores(self):
        result = self.run_helper("visible-ready")
        self.assertIn("DIAL ready", result.stdout)
        self.assertEqual(self.events.read_text().splitlines(), ["2", "1"])
        self.assertEqual(self.state.read_text(), "1")

    def test_timeout_restores(self):
        result = self.run_helper("timeout")
        self.assertIn("timed out", result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["2", "1"])

    def test_user_switch_is_preserved(self):
        self.run_helper("user-switch")
        self.assertEqual(self.events.read_text().splitlines(), ["2"])
        self.assertEqual(self.state.read_text(), "3")

    def test_no_server_does_not_switch(self):
        self.run_helper("no-server")
        self.assertEqual(self.events.read_text(), "")

    def test_wrong_window_pid_does_not_switch(self):
        self.run_helper("visible-ready", wrong_pid=True)
        self.assertEqual(self.events.read_text(), "")

    def test_already_visible_does_not_switch(self):
        self.run_helper("visible-ready", start="2")
        self.assertEqual(self.events.read_text(), "")
        self.assertEqual(self.state.read_text(), "2")


if __name__ == "__main__":
    unittest.main()
