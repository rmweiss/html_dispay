#!/usr/bin/env python3
"""Independent VacuumTube MPRIS observer and MQTT bridge."""
import argparse
from dataclasses import dataclass, replace
import hashlib
import json
import logging
import math
import os
import queue
import signal
import threading
import urllib.error
import urllib.parse
import urllib.request

LOG = logging.getLogger("vacuumtube-mqtt")
UNIT = "html-display-vacuumtube.service"
MPRIS_PREFIX = "org.mpris.MediaPlayer2."
PLAYER = "org.mpris.MediaPlayer2.Player"
PROPERTIES = "org.freedesktop.DBus.Properties"
PLAYER_PATH = "/org/mpris/MediaPlayer2"
TIMEOUT = 2.0
COMMANDS = {"play": "Play", "resume": "Play", "pause": "Pause", "stop": "Stop"}
DEFAULT_PREFIX = "html-display/vacuumtube"


@dataclass(frozen=True)
class Snapshot:
    receiver_ready: bool = False
    playback: str | None = None
    title: str = ""
    artist: str = ""
    position: str = ""
    duration: str = ""
    player_pid: int = 0
    player_owner: str = ""
    screensaver: bool | None = None


def text(value):
    # HA sensor state length is limited; do not publish unbounded web metadata.
    return value[:255] if isinstance(value, str) else ""


def seconds(value):
    try:
        number = float(value) / 1_000_000
        if math.isfinite(number) and number >= 0:
            return f"{number:.1f}"
    except (ValueError, TypeError, OverflowError):
        pass
    return ""


def snapshot_from_properties(ready, props):
    status = props.get("PlaybackStatus")
    state = {"Playing": "playing", "Paused": "paused", "Stopped": "idle"}.get(status) if isinstance(status, str) else None
    if state not in ("playing", "paused"):
        return Snapshot(receiver_ready=ready, playback=state)
    metadata = props.get("Metadata") or {}
    if not hasattr(metadata, "get"):
        metadata = {}
    artists = metadata.get("xesam:artist", [])
    artist = ", ".join(a for a in artists if isinstance(a, str)) if isinstance(artists, (list, tuple)) else ""
    duration = seconds(metadata.get("mpris:length"))
    position = seconds(props.get("Position"))
    if duration and position and float(position) > float(duration):
        position = ""  # inconsistent sample during a track change
    return Snapshot(ready, state, text(metadata.get("xesam:title")), text(artist), position, duration)


def owned_player(daemon, pid, dbus_error):
    """Resolve unique bus owner; never rely on the Chromium instance-name suffix."""
    owners = set()
    for name in daemon.ListNames(timeout=TIMEOUT):
        if not name.startswith(MPRIS_PREFIX):
            continue
        try:
            owner = str(daemon.GetNameOwner(name, timeout=TIMEOUT))
            if owner.startswith(":") and int(daemon.GetConnectionUnixProcessID(owner, timeout=TIMEOUT)) == pid:
                owners.add(owner)
        except dbus_error:
            # The advertised name may disappear during enumeration.
            continue
    return next(iter(owners)) if len(owners) == 1 else None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def clean_restart_timestamp(substate, props):
    # CLD_EXITED (1) with status zero, in the automatic restart delay.
    # A manual stop/restart or crash is not an intentional-exit indication.
    if (substate == "auto-restart" and props.get("Result") == "success"
            and props.get("ExecMainCode") == 1 and props.get("ExecMainStatus") == 0):
        return int(props.get("ExecMainExitTimestampMonotonic", 0))
    return 0


def read_screensaver(path):
    if not path:
        return None
    try:
        with open(path, encoding="ascii") as state:
            return {"ON": True, "OFF": False}.get(state.read(4))
    except (OSError, UnicodeError):
        return None


class Probe:
    def __init__(self, dbus, dial_port, screensaver_path=None):
        self.dbus = dbus
        self.system = None
        self.session = None
        self.screensaver_path = screensaver_path
        self.last_exit = 0
        self.url = f"http://127.0.0.1:{dial_port}/apps/YouTube"
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def reset(self, name):
        bus = getattr(self, name)
        setattr(self, name, None)
        if bus is not None:
            try:
                bus.close()
            except self.dbus.DBusException:
                pass

    def unit_properties(self):
        if self.system is None:
            self.system = self.dbus.SystemBus(private=True)
        manager = self.dbus.Interface(
            self.system.get_object("org.freedesktop.systemd1", "/org/freedesktop/systemd1", introspect=False),
            "org.freedesktop.systemd1.Manager",
        )
        path = manager.GetUnit(UNIT, timeout=TIMEOUT)
        return self.dbus.Interface(
            self.system.get_object("org.freedesktop.systemd1", path, introspect=False), PROPERTIES
        )

    def main_pid(self):
        props = self.unit_properties()
        if props.Get("org.freedesktop.systemd1.Unit", "ActiveState", timeout=TIMEOUT) != "active":
            return 0
        return int(props.Get("org.freedesktop.systemd1.Service", "MainPID", timeout=TIMEOUT))

    def poll_clean_exit(self):
        try:
            props = self.unit_properties()
            unit = "org.freedesktop.systemd1.Unit"
            if props.Get(unit, "SubState", timeout=TIMEOUT) != "auto-restart":
                return False
            service = props.GetAll("org.freedesktop.systemd1.Service", timeout=TIMEOUT)
            stamp = clean_restart_timestamp(
                props.Get(unit, "SubState", timeout=TIMEOUT), service
            )
            if stamp > self.last_exit:
                self.last_exit = stamp
                return True
        except (self.dbus.DBusException, OSError, ValueError, TypeError):
            self.reset("system")
        return False

    def dial_ready(self):
        try:
            # GET is required by the DIAL server. Never read or publish its XML.
            with self.http.open(self.url, timeout=1.0) as response:
                return response.status == 200
        except urllib.error.HTTPError as error:
            error.close()
            return False
        except (OSError, urllib.error.URLError, ValueError):
            return False

    def owner(self, pid):
        if self.session is None:
            self.session = self.dbus.SessionBus(private=True)
        daemon = self.dbus.Interface(
            self.session.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus", introspect=False),
            "org.freedesktop.DBus",
        )
        return owned_player(daemon, pid, self.dbus.DBusException)

    def player_props(self, owner):
        # Address the unique connection owner, not a reassignable well-known name.
        proxy = self.session.get_object(owner, PLAYER_PATH, introspect=False)
        properties = self.dbus.Interface(proxy, PROPERTIES)
        props = properties.GetAll(PLAYER, timeout=TIMEOUT)
        if "Position" not in props and props.get("PlaybackStatus") in ("Playing", "Paused"):
            try:
                props["Position"] = properties.Get(PLAYER, "Position", timeout=TIMEOUT)
            except self.dbus.DBusException:
                pass
        return proxy, props

    def sample(self):
        try:
            pid = self.main_pid()
        except (self.dbus.DBusException, OSError, ValueError):
            self.reset("system")
            return Snapshot()
        if pid <= 0:
            return Snapshot()
        ready = self.dial_ready()
        screensaver = read_screensaver(self.screensaver_path)
        try:
            owner = self.owner(pid)
            if not owner:
                return Snapshot(receiver_ready=ready, screensaver=screensaver)
            _, props = self.player_props(owner)
        except (self.dbus.DBusException, OSError, ValueError):
            self.reset("session")
            return Snapshot(receiver_ready=ready, screensaver=screensaver)
        try:
            if self.main_pid() != pid:
                return Snapshot()
        except (self.dbus.DBusException, OSError, ValueError):
            self.reset("system")
            return Snapshot()
        snap = replace(snapshot_from_properties(ready, props), screensaver=screensaver)
        if snap.playback is not None:
            snap = replace(snap, player_pid=pid, player_owner=owner)
        return snap

    def command(self, action, expected):
        method = COMMANDS.get(action)
        if not method:
            return False
        # Resolve again on every command, even if the previous poll was healthy.
        try:
            pid = self.main_pid()
            if pid <= 0:
                return False
            owner = self.owner(pid)
            if not owner or (pid, owner) != expected:
                return False
            proxy, props = self.player_props(owner)
            if not props.get("CanControl"):
                return False
            required = {"Play": "CanPlay", "Pause": "CanPause"}.get(method)
            if required and not props.get(required):
                return False
            if self.main_pid() != pid:
                return False
            getattr(self.dbus.Interface(proxy, PLAYER), method)(timeout=TIMEOUT)
            return True
        except (self.dbus.DBusException, OSError, ValueError):
            self.reset("system")
            self.reset("session")
            return False

    def close(self):
        self.reset("system")
        self.reset("session")


def device_id(prefix):
    default = "html_display_vacuumtube"
    if prefix == DEFAULT_PREFIX:
        return default
    return default + "_" + hashlib.sha256(prefix.encode()).hexdigest()[:12]


def discovery(prefix):
    base = device_id(prefix)
    device = {"identifiers": [base], "name": "HTML Display VacuumTube", "manufacturer": "HTML Display"}
    controller = {"topic": prefix + "/availability"}
    mpris = {"topic": prefix + "/mpris/availability"}
    result = {}

    def add(kind, key, fields, require_player=True):
        unique = base + "_" + key
        payload = {
            "name": key, "unique_id": unique, "device": device,
            "availability": [controller, mpris] if require_player else [controller],
            "availability_mode": "all", **fields,
        }
        result[f"homeassistant/{kind}/{unique}/config"] = json.dumps(payload, separators=(",", ":"))

    for key in ("playback", "title", "artist", "position", "duration"):
        fields = {"state_topic": f"{prefix}/{key}/state"}
        if key in ("position", "duration"):
            fields["unit_of_measurement"] = "s"
        add("sensor", key, fields)
    add("binary_sensor", "receiver_ready", {
        "state_topic": f"{prefix}/receiver_ready/state",
        "payload_on": "ON", "payload_off": "OFF",
    }, require_player=False)
    add("binary_sensor", "video_active", {
        "state_topic": f"{prefix}/video_active/state",
        "payload_on": "ON", "payload_off": "OFF",
    })
    add("binary_sensor", "screensaver", {
        "state_topic": f"{prefix}/screensaver/state",
        "payload_on": "ON", "payload_off": "OFF",
        "availability": [controller, {"topic": prefix + "/screensaver/availability"}],
    }, require_player=False)
    add("event", "application_exited", {
        "state_topic": prefix + "/application/event",
        "event_types": ["clean_exit"],
    }, require_player=False)
    for key in ("play", "pause", "stop"):
        add("button", key, {"command_topic": f"{prefix}/playback/set", "payload_press": key})
    return result


class Bridge:
    def __init__(self, client, prefix):
        self.client = client
        self.prefix = prefix
        self.lock = threading.Lock()
        self.connected = False
        self.generation = 0
        self.identity = None
        self.cache = {}
        self.commands = queue.Queue(maxsize=32)
        self.discovery = discovery(prefix)
        client.on_connect = self.on_connect
        client.on_disconnect = self.on_disconnect
        client.on_message = self.on_message
        client.will_set(prefix + "/availability", "offline", qos=1, retain=True)

    def publish(self, topic, payload):
        # Caller holds lock; skip unchanged retained messages.
        if self.cache.get(topic) == payload:
            return True
        info = self.client.publish(topic, payload, qos=1, retain=True)
        if info.rc == 0:
            self.cache[topic] = payload
            return True
        return False

    def on_connect(self, client, userdata, flags, reason_code, properties):
        with self.lock:
            if reason_code != 0:
                self.connected = False
                LOG.warning("MQTT connection rejected: %s", reason_code)
                return
            self.connected = True
            self.generation += 1
            self.identity = None
            self.cache.clear()
            # Stale retained values are not actionable until the first fresh poll.
            self.publish(self.prefix + "/availability", "offline")
            self.publish(self.prefix + "/mpris/availability", "offline")
            self.publish(self.prefix + "/screensaver/availability", "offline")
            client.subscribe(self.prefix + "/playback/set", qos=0)
        LOG.info("MQTT connected")

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        with self.lock:
            self.connected = False
            self.generation += 1
            self.cache.clear()
        LOG.info("MQTT disconnected: %s", reason_code)

    def on_message(self, client, userdata, message):
        if message.retain or message.topic != self.prefix + "/playback/set" or len(message.payload) > 32:
            return
        try:
            action = message.payload.decode("ascii").strip().lower()
        except UnicodeError:
            return
        if action not in COMMANDS:
            return
        with self.lock:
            if not self.connected or self.identity is None:
                return
            try:
                self.commands.put_nowait((self.generation, action, self.identity))
            except queue.Full:
                LOG.warning("MQTT command queue full")

    def next_command(self):
        with self.lock:
            while True:
                try:
                    generation, action, identity = self.commands.get_nowait()
                except queue.Empty:
                    return None
                if self.connected and generation == self.generation and identity == self.identity:
                    return action, identity

    def publish_snapshot(self, snap):
        with self.lock:
            if not self.connected:
                return
            prefix = self.prefix
            def state(key, value):
                return self.publish(f"{prefix}/{key}/state", value)

            ok = True
            if snap.playback is None:
                ok &= self.publish(prefix + "/mpris/availability", "offline")
            if snap.screensaver is None:
                ok &= self.publish(prefix + "/screensaver/availability", "offline")
            for topic, payload in self.discovery.items():
                ok &= self.publish(topic, payload)
            ok &= state("receiver_ready", "ON" if snap.receiver_ready else "OFF")
            ok &= state("playback", snap.playback or "unknown")
            ok &= state("title", snap.title)
            ok &= state("artist", snap.artist)
            ok &= state("position", snap.position)
            ok &= state("duration", snap.duration)
            ok &= state("screensaver", "ON" if snap.screensaver is True else "OFF" if snap.screensaver is False else "")
            # The availability topic, not a fake OFF, handles an unknown session.
            active = "ON" if snap.playback in ("playing", "paused") else "OFF" if snap.playback == "idle" else ""
            if active:
                ok &= state("video_active", active)
            else:
                ok &= state("video_active", "")
            if snap.screensaver is not None and ok:
                ok &= self.publish(prefix + "/screensaver/availability", "online")
            if snap.playback is not None and ok:
                ok &= self.publish(prefix + "/mpris/availability", "online")
            if ok:
                ok &= self.publish(prefix + "/availability", "online")
            self.identity = (snap.player_pid, snap.player_owner) if (
                ok and snap.playback is not None and snap.player_pid > 0 and snap.player_owner
            ) else None

    def publish_clean_exit(self):
        # A transient event: no retained message, cache, or offline replay.
        with self.lock:
            if self.connected:
                info = self.client.publish(self.prefix + "/application/event",
                                           '{"event_type":"clean_exit"}', qos=0, retain=False)
                if info.rc != 0:
                    LOG.warning("Could not publish clean exit event")

    def close(self):
        # Acknowledge retained offline state before normal disconnect (LWT is
        # for unexpected shutdown); do not block the MQTT callback thread.
        infos = []
        with self.lock:
            if self.connected:
                for suffix in ("/screensaver/availability", "/mpris/availability", "/availability"):
                    infos.append(self.client.publish(self.prefix + suffix, "offline", qos=1, retain=True))
        for info in infos:
            try:
                if info.rc == 0:
                    info.wait_for_publish(timeout=2)
            except (RuntimeError, ValueError):
                pass
        self.client.disconnect()
        self.client.loop_stop()


def parse_broker(raw):
    parts = urllib.parse.urlsplit(raw)
    if (parts.scheme != "tcp" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("broker must be tcp://host[:port], without credentials")
    port = parts.port if parts.port is not None else 1883
    if not 1 <= port <= 65535:
        raise ValueError("invalid MQTT port")
    return parts.hostname, port


def main():
    import dbus
    import paho.mqtt.client as mqtt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker", default=os.environ.get("VACUUMTUBE_MQTT_BROKER", "tcp://192.168.10.12:1883"))
    parser.add_argument("--prefix", default=os.environ.get("VACUUMTUBE_MQTT_PREFIX", DEFAULT_PREFIX))
    parser.add_argument("--dial-port", type=int, default=os.environ.get("VACUUMTUBE_DIAL_PORT", "18100"))
    args = parser.parse_args()
    if (not args.prefix or len(args.prefix) > 180 or any(c in args.prefix for c in "#+\x00")
            or any(not part for part in args.prefix.split("/"))):
        parser.error("invalid MQTT prefix")
    if not 1024 <= args.dial_port <= 65535:
        parser.error("invalid DIAL port")
    try:
        host, port = parse_broker(args.broker)
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    os.environ["XDG_RUNTIME_DIR"] = runtime
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id="vt-" + hashlib.sha256(args.prefix.encode()).hexdigest()[:16],
                         protocol=mqtt.MQTTv311, clean_session=True)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.max_queued_messages_set(128)
    bridge = Bridge(client, args.prefix)
    probe = Probe(dbus, args.dial_port, os.environ.get("VACUUMTUBE_SCREENSAVER_STATE"))
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    client.connect_async(host, port, keepalive=20)
    client.loop_start()
    try:
        while not stop.is_set():
            command = bridge.next_command()
            if command and not probe.command(*command):
                LOG.warning("Transport %s unavailable or refused", command[0])
            exited = probe.poll_clean_exit()
            bridge.publish_snapshot(probe.sample())
            if exited:
                bridge.publish_clean_exit()
            stop.wait(1)
    finally:
        bridge.close()
        probe.close()


if __name__ == "__main__":
    main()
