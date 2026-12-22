"""Offline controller tests (no broker, DBus daemon or Python packages needed)."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import controller as vt


class BusError(Exception):
    pass


class FakeDaemon:
    def __init__(self, names):
        self.names = names

    def ListNames(self, **kwargs):
        return list(self.names)

    def GetNameOwner(self, name, **kwargs):
        value = self.names[name]
        if value is None:
            raise BusError()
        return value[0]

    def GetConnectionUnixProcessID(self, owner, **kwargs):
        return next(pid for value in self.names.values() if value is not None
                    for unique, pid in [value] if owner == unique)


class TestState(unittest.TestCase):
    def test_exact_owner_not_kiosk(self):
        daemon = FakeDaemon({
            vt.MPRIS_PREFIX + "chromium.instance999": (":1.1", 942),
            vt.MPRIS_PREFIX + "chromium.instance942": (":1.2", 6383),
            vt.MPRIS_PREFIX + "gone": None,
            "unrelated": (":1.3", 6383),
        })
        self.assertEqual(vt.owned_player(daemon, 6383, BusError), ":1.2")
        self.assertIsNone(vt.owned_player(daemon, 55, BusError))

    def test_ambiguous_owner_refused(self):
        daemon = FakeDaemon({
            vt.MPRIS_PREFIX + "one": (":1.1", 5),
            vt.MPRIS_PREFIX + "two": (":1.2", 5),
        })
        self.assertIsNone(vt.owned_player(daemon, 5, BusError))

    def test_snapshot_metadata_and_units(self):
        snap = vt.snapshot_from_properties(True, {
            "PlaybackStatus": "Playing", "Position": 5_123_000,
            "Metadata": {"xesam:title": "A video", "xesam:artist": ["One", "Two"],
                         "mpris:length": 120_000_000},
        })
        self.assertEqual(snap, vt.Snapshot(True, "playing", "A video", "One, Two", "5.1", "120.0"))

    def test_stop_and_unknown_clear_old_metadata(self):
        stale = {"Position": 123, "Metadata": {"xesam:title": "old"}}
        self.assertEqual(vt.snapshot_from_properties(True, {**stale, "PlaybackStatus": "Stopped"}),
                         vt.Snapshot(True, "idle"))
        self.assertEqual(vt.snapshot_from_properties(True, stale), vt.Snapshot(True))
        self.assertEqual(vt.snapshot_from_properties(True, {**stale, "PlaybackStatus": "future"}),
                         vt.Snapshot(True))

    def test_invalid_metrics_are_empty(self):
        snap = vt.snapshot_from_properties(True, {
            "PlaybackStatus": "Paused", "Position": 9_000_000,
            "Metadata": {"mpris:length": 1_000_000, "xesam:artist": "not array"},
        })
        self.assertEqual(snap, vt.Snapshot(True, "paused", "", "", "", "1.0"))
        self.assertEqual(vt.seconds(float("nan")), "")
        self.assertEqual(vt.seconds(-100), "")

    def test_screensaver_state_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "screensaver"
            self.assertIsNone(vt.read_screensaver(path))
            for payload, expected in (("ON", True), ("OFF", False), ("bad", None), ("ONx", None)):
                path.write_text(payload)
                self.assertIs(vt.read_screensaver(path), expected)

    def test_clean_exit_requires_successful_automatic_restart(self):
        good = {"Result": "success", "ExecMainCode": 1, "ExecMainStatus": 0,
                "ExecMainExitTimestampMonotonic": 12345}
        self.assertEqual(vt.clean_restart_timestamp("auto-restart", good), 12345)
        for state in ("running", "dead", "stop-sigterm", "start"):
            self.assertEqual(vt.clean_restart_timestamp(state, good), 0)
        for bad in ({"Result": "exit-code"}, {"ExecMainCode": 2}, {"ExecMainStatus": 1},
                    {"ExecMainExitTimestampMonotonic": 0}):
            self.assertEqual(vt.clean_restart_timestamp("auto-restart", {**good, **bad}), 0)

    def test_prefix_identity_and_broker(self):
        self.assertNotEqual(vt.device_id("other/a"), vt.device_id("other_a"))
        self.assertEqual(vt.parse_broker("tcp://192.168.1.2:1884"), ("192.168.1.2", 1884))
        for bad in ("mqtt://host", "tcp://host:0", "tcp://user@host", "tcp://host/path"):
            with self.assertRaises(ValueError):
                vt.parse_broker(bad)


class FakeProbe(vt.Probe):
    def __init__(self):
        super().__init__(SimpleNamespace(DBusException=BusError, Interface=lambda proxy, name: proxy), 18100)
        self.pid = 100
        self.unique = ":1.2"
        self.ready = True
        self.props = {"PlaybackStatus": "Paused", "CanControl": True, "CanPlay": True, "CanPause": True}
        self.calls = []
        self.changed_pid = False

    def main_pid(self):
        return self.pid

    def dial_ready(self):
        return self.ready

    def owner(self, pid):
        return self.unique

    def player_props(self, owner):
        if self.changed_pid:
            self.pid += 1
        proxy = SimpleNamespace(**{
            name: lambda _name=name, **kwargs: self.calls.append((owner, _name))
            for name in ("Play", "Pause", "Stop")
        })
        return proxy, self.props


class TestProbe(unittest.TestCase):
    def test_ready_without_mpris_is_unknown(self):
        probe = FakeProbe()
        probe.unique = None
        self.assertEqual(probe.sample(), vt.Snapshot(True))
        probe.pid = 0
        self.assertEqual(probe.sample(), vt.Snapshot())

    def test_exit_is_observed_once(self):
        probe = FakeProbe()
        state = {"substate": "auto-restart", "stamp": 123}
        props = SimpleNamespace(
            Get=lambda *a, **kw: state["substate"],
            GetAll=lambda *a, **kw: {"Result": "success", "ExecMainCode": 1, "ExecMainStatus": 0,
                                     "ExecMainExitTimestampMonotonic": state["stamp"]},
        )
        probe.unit_properties = lambda: props
        self.assertTrue(probe.poll_clean_exit())
        self.assertFalse(probe.poll_clean_exit())
        state["substate"] = "running"
        self.assertFalse(probe.poll_clean_exit())
        state.update(substate="auto-restart", stamp=456)
        self.assertTrue(probe.poll_clean_exit())

    def test_screensaver_independent_of_player(self):
        probe = FakeProbe()
        probe.unique = None
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "screensaver"
            path.write_text("ON")
            probe.screensaver_path = path
            self.assertEqual(probe.sample(), vt.Snapshot(True, screensaver=True))
            probe.pid = 0
            self.assertIsNone(probe.sample().screensaver)

    def test_command_targets_verified_owner(self):
        probe = FakeProbe()
        self.assertTrue(probe.command("play", (100, ":1.2")))
        self.assertEqual(probe.calls, [(":1.2", "Play")])
        probe.unique = ":1.3"
        self.assertFalse(probe.command("stop", (100, ":1.2")))
        self.assertTrue(probe.command("stop", (100, ":1.3")))
        self.assertEqual(probe.calls[-1], (":1.3", "Stop"))

    def test_command_checks_capabilities_and_restart(self):
        probe = FakeProbe()
        probe.props["CanPause"] = False
        self.assertFalse(probe.command("pause", (100, ":1.2")))
        self.assertFalse(probe.command("arbitrary", (100, ":1.2")))
        probe.changed_pid = True
        self.assertFalse(probe.command("stop", (100, ":1.2")))
        self.assertEqual(probe.calls, [])


class FakeMQTT:
    def __init__(self):
        self.messages = []
        self.will = None
        self.sub = None

    def will_set(self, topic, data, **kwargs):
        self.will = (topic, data, kwargs)

    def publish(self, topic, data, **kwargs):
        self.messages.append((topic, data, kwargs))
        return SimpleNamespace(rc=0, wait_for_publish=lambda **kwargs: None)

    def subscribe(self, topic, **kwargs):
        self.sub = topic

    def disconnect(self):
        pass

    def loop_stop(self):
        pass


class TestMQTT(unittest.TestCase):
    def setUp(self):
        self.client = FakeMQTT()
        self.bridge = vt.Bridge(self.client, vt.DEFAULT_PREFIX)
        self.base = vt.DEFAULT_PREFIX
        self.bridge.on_connect(self.client, None, None, 0, None)

    def last(self, suffix):
        return next(data for topic, data, _ in reversed(self.client.messages)
                    if topic == self.base + suffix)

    def test_availability_and_state_order(self):
        self.assertEqual(self.client.will[0:2], (self.base + "/availability", "offline"))
        self.bridge.publish_snapshot(vt.Snapshot(True))
        self.assertEqual(self.last("/receiver_ready/state"), "ON")
        self.assertEqual(self.last("/playback/state"), "unknown")
        self.assertEqual(self.last("/mpris/availability"), "offline")
        self.assertEqual(self.last("/availability"), "online")
        self.bridge.publish_snapshot(vt.Snapshot(True, "playing", "video"))
        self.assertEqual(self.last("/mpris/availability"), "online")
        self.assertEqual(self.last("/video_active/state"), "ON")
        self.bridge.publish_snapshot(vt.Snapshot(True, "idle"))
        self.assertEqual(self.last("/video_active/state"), "OFF")
        self.assertEqual(self.last("/title/state"), "")

    def test_discovery_requires_both_availabilities(self):
        d = vt.discovery(self.base)
        cfg = json.loads(d["homeassistant/sensor/html_display_vacuumtube_playback/config"])
        self.assertEqual(cfg["availability_mode"], "all")
        self.assertEqual(len(cfg["availability"]), 2)
        ready = json.loads(d["homeassistant/binary_sensor/html_display_vacuumtube_receiver_ready/config"])
        self.assertEqual(len(ready["availability"]), 1)
        button = json.loads(d["homeassistant/button/html_display_vacuumtube_stop/config"])
        self.assertEqual(button["command_topic"], self.base + "/playback/set")

    def test_screensaver_and_exit_discovery(self):
        d = vt.discovery(self.base)
        screen = json.loads(d["homeassistant/binary_sensor/html_display_vacuumtube_screensaver/config"])
        self.assertEqual(screen["availability"], [
            {"topic": self.base + "/availability"},
            {"topic": self.base + "/screensaver/availability"},
        ])
        event = json.loads(d["homeassistant/event/html_display_vacuumtube_application_exited/config"])
        self.assertEqual(event["event_types"], ["clean_exit"])
        self.assertEqual(event["state_topic"], self.base + "/application/event")
        self.bridge.publish_snapshot(vt.Snapshot(True, screensaver=True))
        self.assertEqual(self.last("/screensaver/state"), "ON")
        self.assertEqual(self.last("/screensaver/availability"), "online")
        self.assertEqual(self.last("/mpris/availability"), "offline")
        self.bridge.publish_snapshot(vt.Snapshot(True, screensaver=False))
        self.assertEqual(self.last("/screensaver/state"), "OFF")
        self.bridge.publish_snapshot(vt.Snapshot())
        self.assertEqual(self.last("/screensaver/availability"), "offline")

    def test_exit_event_never_retained_or_replayed(self):
        self.bridge.publish_clean_exit()
        events = [m for m in self.client.messages if m[0] == self.base + "/application/event"]
        self.assertEqual(events, [(self.base + "/application/event", '{"event_type":"clean_exit"}',
                                   {"qos": 0, "retain": False})])
        self.bridge.on_disconnect(self.client, None, None, 0, None)
        self.bridge.publish_clean_exit()
        self.bridge.on_connect(self.client, None, None, 0, None)
        self.bridge.publish_snapshot(vt.Snapshot())
        self.assertEqual(len([m for m in self.client.messages if m[0] == self.base + "/application/event"]), 1)

    def test_no_duplicate_state_updates(self):
        snap = vt.Snapshot(True, "paused")
        self.bridge.publish_snapshot(snap)
        n = len(self.client.messages)
        self.bridge.publish_snapshot(snap)
        self.assertEqual(len(self.client.messages), n)

    def send(self, payload, retain=False, topic=None):
        self.bridge.on_message(self.client, None, SimpleNamespace(
            retain=retain, topic=topic or self.base + "/playback/set", payload=payload,
        ))

    def test_retained_invalid_and_stale_commands(self):
        self.send(b"play", retain=True)
        self.send(b"anything")
        self.send(b"stop", topic="html-display/mpv/playback/set")
        self.assertIsNone(self.bridge.next_command())
        self.send(b"pause")
        self.assertIsNone(self.bridge.next_command())  # no observed owner yet
        self.bridge.publish_snapshot(vt.Snapshot(True, "paused", player_pid=100, player_owner=":1.2"))
        self.send(b"pause")
        self.assertEqual(self.bridge.next_command(), ("pause", (100, ":1.2")))
        self.send(b"stop")
        self.bridge.on_disconnect(self.client, None, None, 0, None)
        self.bridge.on_connect(self.client, None, None, 0, None)
        self.assertIsNone(self.bridge.next_command())

    def test_command_not_delivered_to_new_player(self):
        self.bridge.publish_snapshot(vt.Snapshot(True, "paused", player_pid=100, player_owner=":1.2"))
        self.send(b"stop")
        self.bridge.publish_snapshot(vt.Snapshot(True, "playing", player_pid=101, player_owner=":1.3"))
        self.assertIsNone(self.bridge.next_command())

    def test_reconnect_republishes_and_shutdown_offline(self):
        self.bridge.publish_snapshot(vt.Snapshot(True, "paused"))
        self.bridge.on_disconnect(self.client, None, None, 0, None)
        self.bridge.on_connect(self.client, None, None, 0, None)
        self.assertEqual(self.last("/availability"), "offline")
        self.bridge.publish_snapshot(vt.Snapshot(True, "paused"))
        self.assertEqual(self.last("/availability"), "online")
        self.bridge.close()
        self.assertEqual(self.last("/availability"), "offline")


if __name__ == "__main__":
    unittest.main()
