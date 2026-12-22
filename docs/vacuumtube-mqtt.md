# VacuumTube MQTT controller

**Status:** stage 1 receiver confirmed on the N100 after cold boot, including
brief visibility initialization, return to Chromium, and casting with audio
while hidden. The stage 2 MPRIS/MQTT controller and HA workspace switching were confirmed
on the appliance. The screensaver and clean-exit signals below are new and
require appliance acceptance. See the
[VacuumTube evaluation](vacuumtube.md).

The receiver remains managed by html-display-vacuumtube.service.
The independent html-display-vacuumtube-controller.service runs as display,
polls roughly once per second, and reconnects to the trusted MQTT broker.
It does not launch/stop the receiver process, call Sway, switch workspaces,
control brightness, replace MPV, or arbitrate simultaneous Takeover streams.
HA owns workspace/brightness policy; continue to avoid concurrent MPV and
VacuumTube audio in Takeover until arbitration is implemented.

## Enable

After enabling and testing the persistent receiver as described in
[vacuumtube.md](vacuumtube.md), add MQTT options to its existing block in
config/nixos/configuration.nix:

~~~nix
services.htmlDisplayVacuumTube = {
  enable = true;
  openFirewall = true; # only on a trusted network, optionally restrict interface
  mqtt = {
    enable = true;
    broker = "tcp://192.168.10.12:1883";
    prefix = "html-display/vacuumtube";
  };
};
~~~

Keep existing receiver options if different. mqtt.enable defaults to false;
the broker/prefix shown are defaults. Use a distinct prefix per receiver;
the MPV prefix is not allowed. No new inbound network port is opened by the
MQTT controller. The broker is TCP without TLS or credentials, matching
the appliance's existing MQTT assumption; only use a trusted, access-controlled
broker/network. The controller uses Nixpkgs Python with dbus-python and
paho-mqtt; no fork of the MPV implementation or pip installation on the
appliance is needed.

Build before activation:

~~~sh
sudo nixos-rebuild build
sudo nixos-rebuild switch
systemctl status html-display-vacuumtube-controller --no-pager
journalctl -u html-display-vacuumtube-controller -f
~~~

No Sway reload is needed for this controller-only change.

## State and identity

The controller reads the receiver's ActiveState and MainPID on the system
D-Bus, then enumerates the display user's MPRIS services and resolves
their unique D-Bus connection owners and actual Unix PIDs. Only a unique
owner matching the current positive MainPID is accepted. A Chromium
instance suffix is never used to guess the target. It revalidates PID
identity for sampling and each command; the command is addressed to the
unique connection owner, not the reassignable well-known name. A service
restart or missing/ambiguous owner never falls back to kiosk Chromium.

The local HTTP /apps/YouTube status independently measures receiver
readiness (200 and active systemd service); the XML response is not
read or published. MPRIS may not exist before the first active media
session. Receiver ready and MPRIS available are therefore deliberately
different: a missing MPRIS service is unknown, not a guessed idle/stop.
A direct MPRIS Stopped query maps to idle.

Metadata, position and duration are best effort: Electron may report
stale information on track transitions. Convert MPRIS microseconds to
seconds, discard inconsistent position greater than known duration, and
clear metadata on idle or unavailable. No source URL, screen/session ID,
artwork, unique YouTube video ID or buffering metric is published. Titles
and artist names are retained on the broker while known and may reveal
viewing activity; they are cleared on idle or unavailability on a
successful poll.

## MQTT contract

Default prefix: html-display/vacuumtube.

| Suffix | Value |
| --- | --- |
| /availability | online once a fresh poll has been published; offline on controller disconnect (retained Last Will) |
| /mpris/availability | online only with a verified matching MPRIS owner and known playback status; offline otherwise |
| /receiver_ready/state | ON when the receiver service is active and local DIAL application responds HTTP 200; otherwise OFF |
| /playback/state | playing, paused, idle, or unknown |
| /title/state | title, empty when unknown or idle |
| /artist/state | channel/artist(s), empty when unknown or idle |
| /position/state | seconds, empty when unknown or idle |
| /duration/state | seconds, empty when unknown or idle |
| /video_active/state | ON playing/paused, OFF idle, empty when unavailable |
| /screensaver/availability | online if the patched module reports state for the current service; offline otherwise |
| /screensaver/state | ON while dimmed, OFF while undimmed, empty when unavailable |
| /application/event | non-retained JSON event with event_type clean_exit during a successful automatic restart |
| /playback/set | play (or resume), pause, stop; do **not** retain commands |

State and HA discovery are retained; application events are not retained or replayed. State changes are published with QoS 1;
unchanged values are suppressed; on reconnect the controller clears its
publication cache, marks stale data unavailable, republishes discovery and
fresh status, then marks availability online. Replayed retained commands
are ignored. Commands are sent only to the verified current owner and
subject to reported MPRIS CanControl/CanPlay/CanPause capabilities.
A missing player or refused command is logged, not queued for the next
player process. Stop is MPRIS Stop, not stopping the systemd receiver;
the desktop evaluation observed a blank screen after it, so explicitly
test recovery by casting again.

## Home Assistant

MQTT Discovery creates a separate HTML Display VacuumTube device with
playback, title, artist, position and duration sensors, receiver-ready
and video-active binary sensors, and play/pause/stop buttons. The playback
sensors and buttons require **both** controller and MPRIS availability;
the receiver-ready sensor requires controller availability only.
Before the first MPRIS session the playback entities may be unavailable
even though receiver_ready is ON. Discovery IDs at the default prefix
use html_display_vacuumtube_*. Custom prefixes use a deterministic suffix
to avoid collisions.

The native MQTT integration does not discover a media_player entity.
As with [MPV](home-assistant-mpv.md), a template media player can be
added later if desired. Use the playback sensor, not receiver_ready,
for future visibility automations. No workspace policy is built into
this controller.

## Screensaver and clean exit

Phone D-pad navigation was confirmed to reset VacuumTube's built-in
screensaver timer (Dec 22, 2026). The receiver's existing screensaver module
now reports its dim/undim transitions to a private, atomically replaced
runtime file. The controller reads the file only while the receiver is
active. It is cleared on launch and removed with the service runtime
directory. No new listening port or input capture is needed. A custom
unpatched VacuumTube package leaves the sensor unavailable.

Home Assistant discovers **screensaver** (binary sensor), independent of
MPRIS. Enable the screensaver and set its timeout in VacuumTube settings;
the signal follows that exact built-in behavior, including video previews
and pause handling. The binary sensor is ON when the overlay is activated,
OFF when it is inactive. Trigger on OFF -> ON, with a condition that the
HTML Display Workspace selector is currently VacuumTube. An inactive
workspace can also become idle; do not switch away from other applications.

Home Assistant also discovers **application_exited** (event entity).
Pressing Back repeatedly on the casting remote was observed to cause a
successful exit and automatic five-second restart. The controller detects
systemd's auto-restart substate with Result=success, ExecMainCode=CLD_EXITED
and ExecMainStatus=0, and emits clean_exit once per observed monotonic exit
timestamp. This is a best-effort live indication, not proof of user intent:
other clean self-exits can also qualify, and a short or missed restart
window or broker outage can lose an event. Explicit systemctl stops/restarts
and nonzero crashes are not intended to qualify. Events are non-retained
and not queued for future reconnects.

Use an MQTT trigger on html-display/vacuumtube/application/event (JSON
event_type clean_exit), or a State trigger on the discovered event entity
with a condition that its event_type attribute is clean_exit. For a state
trigger exclude unknown/unavailable old or new state to avoid availability
transitions. Also require the Workspace selector to currently be VacuumTube.
The existing receiver restart and DIAL initialization helper are unchanged.
Do not treat the receiver's startup/readiness transition as a request to
show its workspace.

### Additional signal tests

1. Temporarily disable the existing immediate playback-stop workspace
   automation. Set VacuumTube's screensaver timeout to one minute.
2. With VacuumTube visible and no video preview playing, navigate using
   the phone. Confirm screensaver stays OFF until one minute of inactivity,
   then changes to ON. Press a direction button and confirm OFF again.
3. While playing, verify the screensaver does not activate. Verify its state
   remains available even if no MPRIS player exists on the menu.
4. While on workspace 2, press Back until exiting; inspect the application
   event and service log. Confirm exactly one clean_exit indication, the
   existing five-second restart and successful DIAL recovery.
5. Check an administrative restart and stop/start do not produce the event.
   Check a controller restart or MQTT reconnect does not replay the event.
6. Enable Home Assistant return automations and verify they only return to
   Chromium when VacuumTube was the selected workspace.

Inspect just the new topics:

~~~sh
mosquitto_sub -h 192.168.10.12 -v \
  -t 'html-display/vacuumtube/screensaver/#' \
  -t 'html-display/vacuumtube/application/event'
~~~

## Acceptance

1. With Chromium visible and the VacuumTube receiver idle, confirm the
   controller is active and the receiver-ready sensor is ON. Playback
   may be unavailable until the first media session.
2. Cast from the phone. Confirm playing, title/artist, and advancing
   position/duration where available. Pause, resume, and end the video.
   Confirm idle and cleared metadata when MPRIS reports Stopped.
3. Use HA buttons for pause, play and stop, then cast again; check that
   the receiver remains running. Example command from a trusted broker:

   ~~~sh
   mosquitto_pub -h 192.168.10.12 -t html-display/vacuumtube/playback/set -m pause
   ~~~

4. Verify identity against systemd MainPID and the display session's
   D-Bus owner PID, including simultaneous kiosk Chromium media. Ensure
   commands do not control Chromium or MPV. Do not mix both Takeover
   audio sources for prolonged testing.
5. Stop the receiver service temporarily: controller remains active,
   receiver_ready goes OFF and playback unavailable. Restart receiver;
   confirm readiness, new PID association and subsequent cast recover
   without restarting the controller.
6. Restart controller and, if practical, broker; check offline
   availability/Last Will, discovery and fresh state, and no replay of
   retained transport commands. Reboot and confirm discovery after
   initialization with Chromium visible.

Inspect topics from a trusted client (may display viewing metadata):

~~~sh
mosquitto_sub -h 192.168.10.12 -v -t 'html-display/vacuumtube/#'
~~~

Local offline tests:

~~~sh
cd config/nixos/modules/vacuumtube-mqtt
python3 -m unittest -v
~~~

These cover owner matching/ambiguity, playback conversion, command
capabilities/restart checks, availability, discovery, reconnect and
retained command handling with mocks. Real D-Bus, paho-mqtt and broker
interoperability, NixOS service evaluation, HA entities, and MPRIS
transport controls still require deployment testing.
