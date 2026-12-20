# VacuumTube: standalone YouTube playback evaluation

**Status (2026-12-20):** Manual evaluation on a Linux desktop and the N100
HTML Display appliance. No VacuumTube service, controller, NixOS module,
permanent firewall rules, or changes to MPV have been implemented. The
existing MPV controller remains the production player.

## Motivation and proposed direction

MPV/yt-dlp YouTube playback has recently required a manually maintained
cookie export (see [MPV controller](mpv-controller.md)). VacuumTube wraps
YouTube's TV/Leanback web application in Electron instead of extracting
media URLs through yt-dlp. It is a candidate for YouTube specifically,
not a replacement for MPV's general video and local-file functionality.
It still depends on YouTube's service and is not guaranteed immune to
playback or account restrictions.

The preferred experiment is a persistent receiver, hidden whenever no
video is active, controlled via MPRIS and CLI deeplinks, with Sway IPC for
foreground takeover. CDP is a possible later extension, not a first-stage
dependency.

## Reported test results

| Capability | Result |
| --- | --- |
| Linux desktop AppImage | Launched; exact version not recorded |
| Native NixOS package | VacuumTube 2.1.1 from nixos-unstable; local channel has 1.7.2 |
| Native Wayland fullscreen on appliance | Worked in existing Sway session, over Chromium |
| YouTube login on appliance | QR sign-in worked in isolated test profile |
| Native mobile casting | Worked on desktop; appliance discovery and playback worked after opening temporary firewall ports |
| Phone pause/resume and minimized playback | Worked on desktop, including audible playback while minimized |
| Queue and reconnect | Generally worked on desktop; queue UI had some usability friction |
| MPRIS status, title, artist, duration, position | Observed on desktop |
| MPRIS stop | Reports Stopped on query; screen becomes black/blank |
| Audio Takeover routing on appliance | Verified PipeWire links to Takeover sink |
| Audio release on appliance | Squeezelite audible again after a short delay on pause, stop or no video, without closing VacuumTube |
| Start a new cast from hidden/idle Sway workspace | Not yet tested |
| MPRIS process identification and polling on appliance | Not yet tested |
| CLI deeplinks | Verified in source, pending runtime tests |
| Natural end of last video, autoplay disabled | Not yet resolved |
| CDP, hardware decode and resource usage | Not tested |

## Reproduce the appliance test

Run these commands as root on HTML Display. The package can be used from a
separate Nixpkgs revision without switching the system to unstable.
The following moving branch was used during evaluation; pin a tested
revision if incorporating it into the declarative deployment.

~~~sh
nix-instantiate --eval -E \
  '(import <nixpkgs> {}).vacuum-tube.version'
# Reported: 1.7.2

nix eval --raw github:NixOS/nixpkgs/nixos-unstable#vacuum-tube.version
# Reported: 2.1.1

VT=$(nix build --no-link --print-out-paths \
  github:NixOS/nixpkgs/nixos-unstable#vacuum-tube)

sudo -u display -H "$VT/bin/VacuumTube" --version
# VacuumTube 2.1.1
~~~

Running even the version check as root failed because Electron requires
sandboxing. Use the display user rather than disabling the sandbox.
The no-link build does not install a service or update the system
configuration; the store path may be garbage-collected later.

Ensure MPV is idle. Launch into the existing native Wayland session,
using a separate persistent test profile:

~~~sh
DISPLAY_UID=$(id -u display)
RUNTIME="/run/user/$DISPLAY_UID"
WAYLAND_SOCKET=$(find "$RUNTIME" -maxdepth 1 \
  -type s -name 'wayland-*' -printf '%f\n' -quit)

sudo -u display -H env \
  XDG_RUNTIME_DIR="$RUNTIME" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=$RUNTIME/bus" \
  WAYLAND_DISPLAY="$WAYLAND_SOCKET" \
  XDG_SESSION_TYPE=wayland \
  XDG_CURRENT_DESKTOP=sway \
  LIBVA_DRIVER_NAME=iHD \
  PULSE_SERVER="unix:$RUNTIME/pulse/native" \
  PULSE_PROP="media.role=Takeover" \
  PULSE_SINK=html-display-takeover \
  "$VT/bin/VacuumTube" \
  --ozone-platform=wayland \
  --portable=/home/display/vacuumtube-test \
  --fullscreen
~~~

If multiple Wayland sockets exist, select the one belonging to the current
Sway session explicitly. The application runs in the terminal; use a
second SSH session for diagnostics. The test profile may contain
authentication cookies and should stay private and outside Git/Nix.

## DIAL casting and temporary firewall

The mobile app initially could not discover the appliance, even after
login. The two listeners were present:

~~~sh
ss -lunp | grep ':1900'
ss -ltnp | grep -Ei 'electron|vacuum'
~~~

Reported UDP 1900 and TCP 46227, both bound to IPv4 wildcard addresses
by Electron (PID 96005 at the time).

VacuumTube starts SSDP discovery on UDP 1900 (multicast 239.255.255.250)
and advertises a DIAL HTTP service on a dynamically assigned TCP port.
The source uses an IPv4 listener, excludes loopback interfaces from
discovery, and has a private-address/Host-header check for HTTP. This is
not a substitute for firewall isolation or authenticated access.

On the trusted test network, discovery started working after:

~~~sh
nixos-firewall-tool open udp 1900
nixos-firewall-tool open tcp 46227
~~~

**46227 was specific to that run**. Recheck after restart. No permanent
firewall configuration was changed. Close the test exceptions afterwards;
if there are no other temporary exceptions to preserve:

~~~sh
nixos-firewall-tool reset
~~~

Reset removes other temporary exceptions too. Do not expose DIAL to
untrusted networks or permanently open a large TCP port range. For
production, evaluate a small upstream/Nix patch allowing a fixed DIAL
HTTP port, or a tightly managed temporary rule limited to the appropriate
trusted interface/network. TV-code pairing is another possible test,
not yet validated on the appliance.

The discovery name and YouTube MDX label are generated from the
hostname, e.g. html-display (VacuumTube). No upstream device-name
option was found. The receiver is implemented in the renderer preload,
so closing the last window on Linux terminates the receiver.

Autoplay while casting has its own control in the phone's expanded
queue panel. Turning off autoplay does not remove manually queued
videos. Test natural end with an empty queue, both when casting and
when playing directly on VacuumTube; previous tests started another video.

## MPRIS behavior (Linux desktop AppImage)

Electron appears as chromium.instance<PID>, not VacuumTube. Multiple
Chromium-based players may coexist. The desktop tests used
playerctl with the full instance name.

~~~sh
playerctl --list-all
PLAYER=chromium.instance108092 # example; replace with actual verified name
playerctl -p "$PLAYER" status
playerctl -p "$PLAYER" metadata
playerctl -p "$PLAYER" position
playerctl -p "$PLAYER" --follow metadata --format \
  '{{status}} | {{title}} | {{position}} / {{mpris:length}} | {{mpris:trackid}}'
watch -n 1 "playerctl -p $PLAYER status"
~~~

Observed:

- Playing and Paused are reported; position advances when playing.
  Metadata includes title, channel/artist, artwork, duration and track ID.
  MPRIS raw time units are microseconds; playerctl position prints seconds.
- After returning to the homepage, a direct status query returned Stopped,
  metadata was unavailable and position was zero.
- An explicit playerctl stop produced a black/blank video screen and
  a direct query returned Stopped. New-cast recovery from this exact
  standby state still needs explicit validation.
- Follow output did not reliably report Stopped; it simply ceased
  reporting Playing/position updates. Blank lines in the earlier captured
  log were manually inserted, not idle events. A one-second status poll
  worked. Do not infer stop from an absence of events.
- The MPRIS track ID stayed identical across several actual videos.
  Title and duration may update independently, and stale position/duration
  persisted across video changes in the observed log (a roughly 230-second
  video temporarily retained a previous 1020-second duration).
  A generic YouTube TV title briefly appears during transitions.
  Do not use the title or track ID as a unique video identifier.
- Standard MPRIS exposes no MPV-style cache metrics or unambiguous
  buffering state. Programmatic pause/resume/seek command behavior and
  accuracy should still be verified on the appliance.

### Avoid conflicting with the kiosk Chromium instance

Chromium constructs its MPRIS service name with a process ID suffix.
There is no normal VacuumTube launch option to rename that service.
Do not select the first player or target the generic chromium name.
Associate each supervised process with the exact D-Bus service, verify
the service owner's PID (including wrapper/child-process relationships)
and re-discover after restarts; distinguish Electron's main PID from its
renderer/audio-service PID.

~~~sh
DISPLAY_UID=$(id -u display)
RUNTIME="/run/user/$DISPLAY_UID"
sudo -u display env XDG_RUNTIME_DIR="$RUNTIME" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=$RUNTIME/bus" \
  busctl --user list
# For a verified candidate:
sudo -u display env XDG_RUNTIME_DIR="$RUNTIME" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=$RUNTIME/bus" \
  busctl --user status org.mpris.MediaPlayer2.chromium.instance108092
~~~

The service name above is an example from the desktop test; use the
actual reported appliance name. The controller should eventually use
direct D-Bus calls (or playerctl for a standalone prototype) and query
PlaybackStatus once per second. MPRIS is not yet a proven source of
canonical YouTube video IDs/URLs.

## Audio observations

No permanent WirePlumber changes were needed. The launch environment
selected the existing Takeover route. With Squeezelite active, the
reported wpctl status showed:

- SqueezeLite stream 101 output_FL/FR linked to HTML Display External,
  priority 10.
- VacuumTube stream 110 output_FL/FR linked to HTML Display Takeover,
  priority 40.
- HDMI master volume remained 75%.

The numeric PipeWire IDs are examples, not persistent identifiers.
The user reported Squeezelite became audible again after a short delay
on pause or stop/idle without closing VacuumTube.

~~~sh
sudo -u display env XDG_RUNTIME_DIR="/run/user/$(id -u display)" wpctl status
~~~

Preserve the existing four-class policy (Takeover > Bluetooth > Browser >
External). MPV and VacuumTube must not play concurrently in Takeover:
same-priority streams can mix. Check browser/Bluetooth arbitration,
relative player gain, repeated pause/stop and crashes during acceptance.
See [audio architecture](audio.md).

## Source findings and remaining standalone tests

The upstream 2.1.1 tag supports CLI deeplinks and forwarding to an
already-running instance via Electron's single-instance mechanism,
including short YouTube share URL normalization. A new CLI invocation
may request focus; unattended account selection and replacement still
need runtime verification. Use the same test profile as the running app:

~~~sh
sudo -u display -H env XDG_RUNTIME_DIR="/run/user/$(id -u display)" \
  "$VT/bin/VacuumTube" \
  --portable=/home/display/vacuumtube-test \
  --deeplink 'https://www.youtube.com/watch?v=ML3cu8VgnXc'
~~~

If necessary, use the complete graphical and D-Bus environment from the
launch command above. Test cold launch, a second invocation, URL
replacement, youtu.be links, and account prompts.

The application suppresses visibility-change handlers and defaults to
not pausing on blur; desktop minimized playback was observed. Sway IPC
can inspect windows and move them to a hidden workspace or scratchpad.
The application does not itself implement an appliance standby mode.
Test with the actual Sway container ID from get_tree, not the Chromium
kiosk window. Ensure existing fullscreen Chromium stays intact;
native Wayland focus requests may be restricted.

On the appliance test, login succeeded. Guest mode/default guest mode
and separate portable profiles are privacy options to investigate for
a shared display; casting with no personal account is not yet tested.
Guide Tabs and userstyles can hide UI elements but are not privacy
boundaries. Keep personal account data off the shared receiver if possible.

CDP can be enabled using --remote-debugging-port=9223 (or flags.txt).
Source modules already use HTML video events and internal player methods
for metadata and seek. If MPRIS is insufficient, test CDP on loopback
only, separate from the kiosk's port 9222. No CDP test has been performed
yet. Hardware acceleration is enabled by default upstream but actual
VA-API decoding, dropped frames, CPU/GPU and memory on the N100 require
measurement; compare against MPV at equal resolution and frame rate.

## Proposed integration (not implemented)

Keep the existing Chromium/TV/brightness services and MPV for arbitrary
media. First test a standalone persistent VacuumTube receiver with:

1. A process supervisor under display, independent of the kiosk control
   server, retaining the profile and exact MPRIS association.
2. One-second MPRIS polling; Playing activates fullscreen takeover,
   Paused retains the visible video, and stable Stopped returns to
   Chromium. A proposed 2–3 second debounce prevents flicker between
   queued videos; tune on the appliance. An unavailable MPRIS service
   must not be mistaken for idle without checking process health.
3. Sway IPC to manage visibility; keep the receiver alive and discoverable
   while hidden. Explicit stop must release audio and return to Chromium,
   and the next cast must work. Recover safely after Sway/receiver crash.
4. CLI deeplinks for explicit URL requests; native casting can start
   outside the controller, so observe it and arbitrate exclusive
   Takeover ownership before showing the player.

After validation, consider a shared backend coordinator behind the existing
REST port 8081 and MQTT contract ([MPV controller](mpv-controller.md),
[Android remote](../android-url-share/README.md),
[Home Assistant](home-assistant-mpv.md)). Keep default replacement and
replace:false semantics, local-file restrictions and HA-owned brightness.
Add an optional backend choice/diagnostic only if needed; avoid misleading
buffer percentages or stale duration. Preserve MPV by default until the
new backend is proven. A standalone test service and coordinator do not
exist yet. Dedicated external Unix IPC would require an upstream change
and is not needed for the first experiment.

### Next test order

- [ ] Verify MPRIS association, polling and transport on NixOS, including
  simultaneous kiosk media.
- [ ] Verify CLI deeplinks and replacement.
- [ ] Hide/restore VacuumTube with Sway IPC; initiate a new cast while hidden
  and idle, then restore the exact preceding Chromium content.
- [ ] Verify stop-to-next-cast, natural completion with autoplay off,
  queue transitions and debounce behavior.
- [ ] Check concurrent Bluetooth/browser audio, gain and crash recovery.
- [ ] Verify hardware decoding and performance.
- [ ] Determine safe persistent discovery/firewall and account/profile setup.
- [ ] Only then design the shared media-controller integration.

## Upstream references

- [VacuumTube 2.1.1 README](https://github.com/shy1132/VacuumTube/blob/v2.1.1/README.md)
- [Main process / command-line parsing](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/index.js)
- [Leanback DIAL and deeplink bridge](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/index.js)
- [DIAL HTTP listener](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/dial/http.js)
- [DIAL discovery](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/dial/discover.js)
- [Chromium MPRIS service naming](https://github.com/chromium/chromium/blob/main/components/system_media_controls/linux/system_media_controls_linux.cc)
- [Nixpkgs package](https://github.com/NixOS/nixpkgs/blob/nixos-unstable/pkgs/by-name/va/vacuum-tube/package.nix)
- [YouTube autoplay while casting](https://support.google.com/youtube/answer/6327615)
