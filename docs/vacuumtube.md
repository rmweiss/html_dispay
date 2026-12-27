# VacuumTube: standalone YouTube playback evaluation

**Status (2026-12-21):** Standalone feasibility tests on a Linux desktop
and the N100 HTML Display appliance are substantially complete. Native
casting, background playback, workspace control, audio arbitration and
MPRIS identification/polling have been demonstrated. Long-term playback
reliability remains open. The fixed-port package test was reported to look
good (individual restart logs were not retained). An opt-in, persistent
NixOS receiver service is prepared for appliance acceptance; it is disabled
by default. Cold boot was subsequently verified on the N100: VacuumTube
was briefly visible, Chromium was restored, and casting started with
audio while hidden. The optional [MQTT controller](vacuumtube-mqtt.md)
is now prepared for appliance acceptance; HA workspace controls and MPV
arbitration are not implemented. MPV remains the production general-media
player.

## Motivation and proposed direction

MPV/yt-dlp YouTube playback has recently required a manually maintained
cookie export (see [MPV controller](mpv-controller.md)). VacuumTube wraps
YouTube's TV/Leanback web application in Electron instead of extracting
media URLs through yt-dlp. It is a candidate for YouTube specifically,
not a replacement for MPV's general video and local-file functionality.
It still depends on YouTube's service and is not guaranteed immune to
playback or account restrictions.

The preferred integration is a persistent receiver on a separate Sway
workspace, with MPRIS observation and transport controls and optional CLI
deeplinks. Expose playback state and explicit workspace controls to Home
Assistant (HA); HA owns the visibility switching policy, including whether
to return immediately, after a timeout, or on another condition. Keep the
receiver running when its workspace is not visible. CDP is a possible
later extension, not a first-stage dependency.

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
| Start a new cast from hidden/idle Sway workspace | Verified; audio-only until workspace 2 is selected |
| Switch between Chromium and VacuumTube during playback | Verified; playback continues, phone pause/resume works |
| MPRIS process identification on appliance | Verified: D-Bus owner PID and native Sway window PID match; systemd scope identifies VacuumTube |
| MPRIS polling and service lifecycle on appliance | One-second status polling reported working; service name stable through playback/casting transitions, changes on process restart |
| DIAL TCP listener after restart | Different port observed; new temporary firewall exception required |
| Playback reliability | Both desktop and appliance initially failed with a generic playback error; improved after desktop adblock disabled and subsequent NixOS test; causal relationship and long-term stability unproven |
| CLI deeplinks | Verified in source, pending runtime tests |
| Natural end and stop/disconnect transitions | User reported polling test looked good; individual event timeline and autoplay setting not recorded |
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

## Playback reliability and configuration

During resumed testing, playback stopped after a few seconds with a generic
“something went wrong” message. The desktop AppImage showed the same symptom,
so a NixOS-specific or Sway visibility problem became less likely. Related
upstream reports include [#189](https://github.com/shy1132/VacuumTube/issues/189)
and [#198](https://github.com/shy1132/VacuumTube/issues/198); these are possible
related issues, not a diagnosis of this appliance.

Desktop playback subsequently improved. Comparing the two profiles showed
adblock was enabled on the appliance and disabled on the desktop; the other
observed differences were volume, SponsorBlock UUID and hide_shorts.
The subsequent appliance workspace tests and MPRIS tests succeeded. Adblock
was the suggested controlled variable; whether it alone caused the improvement
was not established. Keep it disabled for subsequent baseline tests, and
record errors, account, video and playback method if failures recur.

VacuumTube 2.1.1 stores application settings in config.json, independently
of the Electron sessionData directory. The AppImage defaults to
`~/.config/VacuumTube/config.json`; our launch uses
`/home/display/vacuumtube-test/config.json`. Compare settings rather than
cloning the login/session profile. With VacuumTube stopped, preserve a
backup before changing a setting:

~~~sh
cp /home/display/vacuumtube-test/config.json \
   /home/display/vacuumtube-test/config.json.backup
sed -i 's/"adblock": true/"adblock": false/' \
  /home/display/vacuumtube-test/config.json
~~~

If importing a configuration file from another machine, ensure it remains
owned by display and preserve the intended appliance volume and identity.
Additional Chromium switches live in flags.txt. YouTube preferences and
login/session data are not necessarily contained in config.json; do not
copy authentication data into the repository or Nix store.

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

**46227 was specific to that run**. A subsequent VacuumTube restart
required opening a different TCP port, confirming that a static exception
for the previous port is insufficient. Recheck after every restart. No
permanent firewall configuration was changed. Close the test exceptions afterwards;
if there are no other temporary exceptions to preserve:

~~~sh
nixos-firewall-tool reset
~~~

Reset removes other temporary exceptions too. Do not expose DIAL to
untrusted networks or permanently open a large TCP port range. For
production, the preferred approach is an optional fixed DIAL port rather
than opening the entire ephemeral range. A tightly managed temporary rule
limited to the trusted network is another option. TV-code pairing is not yet
validated on the appliance.

### Standalone patched package

The upstream 2.1.1 listener calls `server.listen(0, '0.0.0.0', ...)`.
The local [patch](../config/nixos/modules/patches/vacuum-tube-fixed-dial-port.patch)
adds the optional runtime environment variable VACUUMTUBE_DIAL_PORT.
Unset or 0 retains the upstream dynamic-port behavior. A positive decimal
integer from 1 to 65535 selects that TCP port (normal OS privilege checks
still apply); empty, nonnumeric or out-of-range values reject DIAL startup.
If the port is occupied, existing DIAL error handling reports the failure
rather than silently switching to a dynamic port. The SSDP UDP port
remains 1900; discovery already advertises the actual HTTP server port.
This is a local extension, not an upstream option.

The [standalone package override](../config/nixos/modules/vacuum-tube-package.nix)
uses Nixpkgs' existing VacuumTube derivation, with its original dependencies
and wrapper, and appends the patch. Its default Nixpkgs revision is pinned to
`23bf3288d87fd6d46b0f2ef6e7050b770839f5d6` (VacuumTube 2.1.1).
It can be built independently of the opt-in service and building it alone
does not change the running system. To build for manual testing, from the
repository root:

~~~sh
VT=$(nix build --impure --no-link --print-out-paths \
  --expr 'import ./config/nixos/modules/vacuum-tube-package.nix {}')
sudo -u display -H "$VT/bin/VacuumTube" --version
~~~

Stop the existing VacuumTube first. Confirm TCP 18100 is free (`ss -ltnp`).
Use the same launch command and portable profile as above, substituting
the patched VT path and adding `VACUUMTUBE_DIAL_PORT=18100` to the
`sudo -u display -H env ...` environment, before the executable. Port
18100 is a test choice, not a permanent assignment; the patch defaults
to dynamic allocation. On the trusted test network only:

~~~sh
nixos-firewall-tool open udp 1900
nixos-firewall-tool open tcp 18100
ss -lunp | grep ':1900'
ss -ltnp | grep ':18100'
~~~

Verify the listener, phone discovery, casting, and pause/resume; restart
VacuumTube with the same environment and confirm it still listens on
TCP 18100 and can be discovered without adding another firewall rule.
Check that launching without the variable restores the dynamic default.
Use the temporary-firewall cleanup guidance above. Do not configure a
permanent wide-open port range.

Source-level verification: the patch applied cleanly to the upstream
v2.1.1 file and the patched HTTP listener passed standalone Node.js
checks for unset/0, a fixed port, invalid values, and an occupied port
(EADDRINUSE without dynamic fallback). The appliance user subsequently reported the patched test looked good;
individual build/listener/restart logs were not captured. Reconfirm the
fixed port and discovery as part of the persistent-service acceptance test. When upgrading, deliberately
advance the Nixpkgs pin (or pass an explicit pkgs argument), check patch
application, rebuild and repeat the casting/restart tests. Remove the
patch once an equivalent upstream feature is available.

The discovery name and YouTube MDX label are generated from the
hostname, e.g. html-display (VacuumTube). No upstream device-name
option was found. The receiver is implemented in the renderer preload,
so closing the last window on Linux terminates the receiver.

Autoplay while casting has its own control in the phone's expanded
queue panel. Turning off autoplay does not remove manually queued
videos. Test natural end with an empty queue, both when casting and
when playing directly on VacuumTube; previous tests started another video.

## Optional persistent NixOS receiver (stage 1)

The [VacuumTube module](../config/nixos/modules/vacuumtube.nix) is imported
by the appliance configuration but defaults to disabled. The module uses
the pinned patched package, runs as display under
`html-display-vacuumtube.service`, restarts on process exit and follows the
Sway system service lifecycle (without restarting Chromium). It waits for
one live Sway IPC socket, one Wayland socket, session bus, PulseAudio socket,
the loaded VacuumTube workspace assignment and the existing Chromium
window before launching. It refuses to launch over a detected manual
VacuumTube window. It uses exec so systemd's MainPID can identify the
running Electron application once startup completes.

The default profile reuses `/home/display/vacuumtube-test` to preserve
the tested login/settings; a different private directory under
`/home/display/` starts a separate profile. Do not run a manual instance
using the same profile at the same time. The service sets the existing
audio Takeover environment, native Wayland, fullscreen and fixed TCP
18100. The existing Sway configuration assigns only the native app ID
rocks.shy.VacuumTube to workspace 2 and requests no focus/fullscreen.
A bounded, configurable startup-only visibility workaround may briefly
show the receiver if hidden DIAL initialization stalls (see below). No
playback-triggered workspace switching, MPV arbitration or brightness
changes are included. The optional independent MQTT controller provides
state and transport controls; see [controller documentation](vacuumtube-mqtt.md).

### Enable and test on the appliance

Stop the manually launched VacuumTube before enabling. In
`config/nixos/configuration.nix`, set:

~~~nix
services.htmlDisplayVacuumTube = {
  enable = true;
  # Default: profileDir = "/home/display/vacuumtube-test";
  # Default: workspace = 2;
  # Default: dialPort = 18100;
  openFirewall = true; # Only on a trusted network.
  # firewallInterface = "enp1s0"; # Substitute actual LAN interface.
};
~~~

openFirewall defaults to false. When enabled, the module opens only UDP
1900 and the selected TCP DIAL port; set firewallInterface to restrict
the exceptions to the actual trusted LAN interface. Leaving
firewallInterface null explicitly opens these ports globally when
openFirewall is true. Alternatively leave openFirewall disabled and
use the temporary test exceptions above. Never expose DIAL to an
untrusted network.

Use the existing deployment flow (`nixos-rebuild build` before
`nixos-rebuild switch`). The existing Sway service intentionally does not
restart on configuration changes, so reload the running compositor
once to apply the workspace rule. Reuse the sw helper documented in
the Sway section below:

~~~sh
sw reload
systemctl restart html-display-vacuumtube
journalctl -u html-display-vacuumtube -f
~~~

The launcher checks the loaded rule rather than focusing or moving the
kiosk. If the reload has not happened, the launcher waits (up to 60
attempts) and retries on failure. When initialization is enabled, systemd
may report activating while waiting for readiness; check the actual
window/listener and journal. Manual `systemctl stop html-display-vacuumtube` does not restart
it; `systemctl start html-display-vacuumtube` brings it back. Close a
manual instance if the journal reports an existing matching window.

Acceptance checklist:

- Chromium stays visible on workspace 1 at service startup; VacuumTube
  appears fullscreen on the configured workspace, with no focus takeover.
- No new sign-in is required when reusing the test profile.
- TCP 18100 and UDP 1900 are listening; phone discovery and casting work.
- Background audio, pause/resume and manual workspace switching still work.
- Stop/start and restart the service; verify listener and phone casting
  work without reopening the firewall. Check MainPID after launch and its
  MPRIS association.
- Reboot with the module enabled; ensure the kiosk comes up visible and
  VacuumTube is available once the session has started. Check service
  recovery after a VacuumTube exit and (during a maintenance window)
  an intentional Sway restart.
- Disable the module to return to the previous service/firewall
  configuration; reload Sway to remove its workspace rule.

~~~sh
systemctl status html-display-vacuumtube --no-pager
systemctl show html-display-vacuumtube -p MainPID
ss -ltnp | grep ':18100'
ss -lunp | grep ':1900'
sw -t get_tree
sw -t get_workspaces
~~~

Validation in the development environment: launcher Bash syntax and
mocked Sway/session tests pass (ready, workspace rule absent, duplicate
VacuumTube window, ambiguous Wayland session). Run the repeatable tests
with `python3 config/nixos/modules/vacuumtube-launch-test.py` (bash and jq
required). Full Nix evaluation/build, window placement, firewall,
service lifecycle and reboot acceptance must be verified on the appliance.

### Boot and hidden startup diagnostics

The first service activation succeeded: systemd/MainPID matched the
Sway window PID, workspace assignment worked, and TCP 18100 was bound
by an Electron renderer in the service cgroup. Restarting with workspace
1 focused left Chromium visible. On the first reboot, however, the
service was active but the initial YouTube TV load failed with
ERR_INTERNET_DISCONNECTED. NetworkManager had just started. A manual
restart after Wi-Fi connected restored the DIAL listeners.

The service now pulls in and orders after network-online.target.
NetworkManager-wait-online.service was enabled but inactive on the
failed boot, since the original service only ordered after network.target.
This addresses initial interface startup, not guaranteed DNS/Internet
reachability or recovery from later outages. Reboot acceptance remains
pending; a failed page load may still require recovery.

After the manual restart, the phone did not list the receiver even
though TCP 18100 and UDP 1900 were listening and configured firewall
exceptions were present. The appliance had joined SSDP multicast on
wlo1. Packet capture confirmed incoming M-SEARCH and correct unicast
replies advertising the fixed port. The phone browser could retrieve
the XML device description. The /apps/YouTube endpoint initially
returned 404, then 200 with running state after displaying the
VacuumTube workspace; the phone then listed the receiver. A controlled
restart with Chromium visible reproduced the 404-to-200 transition on
switching to workspace 2. Thus the device description and SSDP listener
alone are insufficient readiness checks. The likely issue is hidden
window initialization, not the port patch or firewall.

Adding --disable-renderer-backgrounding, --disable-background-timer-throttling
and --disable-backgrounding-occluded-windows via flags.txt did not solve
this behavior. Restore the pre-test flags file (if one existed), or
remove only these experimental entries before the next test.

### Startup-only visibility workaround (boot acceptance pending)

The experimental Electron BrowserWindow backgroundThrottling: false
patch also failed: the application endpoint remained 404 until workspace
2 was shown. This patch and its service option have been removed; retain
only the fixed-port source patch and the network-online ordering fix.
If backgroundThrottling was explicitly set in the local NixOS config,
remove that now-obsolete option. The actual compositor/rendering cause
remains unproven.

As a practical workaround, a bounded
[initialization helper](../config/nixos/modules/vacuumtube-initialize.sh)
runs once as a systemd ExecStartPost command, after a three-second delay.
The initial background-child invocation exited without logging on the
appliance, but the same helper succeeded when run manually against the
existing process. A temporary systemd ExecStartPost override then
successfully performed the entire sequence automatically: at 19:37:37
it showed workspace 2 (404), at 19:37:38 DIAL was ready, and it restored
workspace 1 before systemd reported the receiver started. The permanent
module now uses that approach with dynamic Sway socket discovery;
the appliance's actual reboot behavior still needs verification.

The helper discovers a single live Sway socket if none was supplied,
verifies that the assigned workspace contains the window whose PID
matches systemd's MainPID, and probes the local DIAL endpoint using HTTP
status only. It never logs the XML body (which can contain session
identifiers). The launcher still execs Electron as the main process.

- If the endpoint responds 200, no workspace switch is made.
- After five consecutive 404 responses with the identified window
  hidden, the helper briefly shows the VacuumTube workspace, but only
  if the original numbered workspace is still focused.
- It polls until 200 or a bounded visible-time timeout (15 seconds plus
  a possible in-flight probe), then restores the previous numbered
  workspace if VacuumTube's workspace is still focused.
- A manual/HA focus change during startup or while waiting is respected
  when observed; the helper does not force focus back after a user
  switches away. It cannot detect a manual request to select the
  already-focused workspace or every transient focus change between polls.
- If no receiver window/HTTP server becomes available, the initial wait
  is bounded (30 socket-discovery attempts and then 30 readiness attempts
  with connection timeout and two-second sleep, capped at 75 seconds);
  no workspace
  switch is attempted. On timeout/stop the helper attempts restoration
  but cannot restore if Sway is no longer reachable. It exits rather
  than restarting or interfering with playback.

The helper runs once per service start and leaves normal switching to
manual controls/HA. Set `services.htmlDisplayVacuumTube.initializeVisible = false;`
to disable it. The default is true. MainPID continues to belong to Electron; the helper
is a systemd post-start control process, not the process supervisor. The
service can report activating until the bounded helper completes; the
unit's startup timeout is 180 seconds. A helper command error is not
itself fatal to the receiver.

Before deploying, remove the temporary runtime override from the diagnosis
(if it exists) so the initialization isn't invoked twice:

~~~sh
rm -f /run/systemd/system/html-display-vacuumtube.service.d/90-initialize-test.conf
systemctl daemon-reload
~~~

After rebuilding, keep Chromium visible and restart the service:

~~~sh
sw workspace number 1
systemctl restart html-display-vacuumtube
journalctl -u html-display-vacuumtube -f
~~~

Observe the startup switch and return; in a second shell poll status
only (use the configured port):

~~~sh
while true; do
  printf '%s ' "$(date +%T)"
  curl --max-time 2 -s -o /dev/null -w '%{http_code}\n' \
    http://127.0.0.1:18100/apps/YouTube
  sleep 2
done
~~~

000 means no HTTP response; 404 means application endpoint unavailable;
200 means application endpoint responds. Check workspace 1 is visible
after 200 (`sw -t get_workspaces`), then test phone discovery/casting
without switching manually. Reboot to test both network-online ordering
and the one-time switch. Watch the journal for timeout or failed restore.

Run the mocked readiness/restore tests with
`python3 config/nixos/modules/vacuumtube-initialize-test.py` (bash, Python
and jq required); actual Electron/Sway startup and cold boot remain
appliance acceptance tests.

## MPRIS behavior (desktop and appliance)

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
actual reported appliance name. On NixOS the MPRIS D-Bus owner and the
Sway window had the same PID (6383 in the captured test). Its D-Bus
owner process was electron (Electron 45.4.1), with systemd user scope
`app-rocks.shy.VacuumTube-6383.scope`. The kiosk Chromium window had
PID 942, on workspace 1. The native VacuumTube window had app ID
`rocks.shy.VacuumTube`, on workspace 2. These PIDs, scope suffixes and
container IDs are per-run examples, not configuration constants.

Run diagnostics as the display user in the existing session. From root,
use nix-shell -p playerctl if needed, then define the helpers:

~~~sh
DISPLAY_UID=$(id -u display)
RUNTIME="/run/user/$DISPLAY_UID"

pc() {
  sudo -u display env XDG_RUNTIME_DIR="$RUNTIME" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$RUNTIME/bus" playerctl "$@"
}
bc() {
  sudo -u display env XDG_RUNTIME_DIR="$RUNTIME" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$RUNTIME/bus" busctl --user "$@"
}

pc --list-all
bc --no-pager list | grep org.mpris.MediaPlayer2
# Substitute exact player name from pc --list-all:
PLAYER=chromium.instance12345
bc status "org.mpris.MediaPlayer2.$PLAYER"
while true; do
  printf '%s ' "$(date +%T)"
  pc -p "$PLAYER" status
  sleep 1
done
~~~

The appliance polling test was reported to look good with workspace 1
visible. The MPRIS name remained stable through playing, stopped and
casting/disconnect/reconnect transitions; a restart ended that lifetime.
The exact per-transition polling output was not retained. Test simultaneous
kiosk media and transport commands explicitly before deployment.

The future controller should use direct D-Bus calls (or playerctl for a
prototype), associate the exact service with the supervised process or
its cgroup, and query PlaybackStatus once per second. Revalidate ownership
on service loss/re-registration or process restart; never guess from the
generic chromium prefix. Distinguish Stopped from an unavailable service
and publish availability independently. Signals can supplement polling
but a silent event stream is not evidence of stop. MPRIS is not yet a proven
source of canonical YouTube video IDs/URLs or buffering metrics.

## Audio observations

These observations were made with the former Squeezelite background player. Sendspin now uses the same External sink; repeat suppression/restoration with Sendspin during appliance acceptance.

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

### Sway workspace lifecycle (verified)

VacuumTube suppresses visibility-change handlers and defaults to not
pausing on blur. Desktop minimized playback also worked. The appliance
uses separate Sway workspaces rather than closing/minimizing the app:
workspace 1 for the existing Chromium kiosk, workspace 2 for VacuumTube.
The app ID is stable across observed launches; the window PID and
container ID are not.

Recreate the shell helper after opening a new root shell; sw is a helper,
not a package (jfsw is unrelated). Select the actual Sway socket if
multiple are present:

~~~sh
DISPLAY_UID=$(id -u display)
RUNTIME="/run/user/$DISPLAY_UID"
SWAY_SOCKET=$(find "$RUNTIME" -maxdepth 1 \
  -type s -name 'sway-ipc.*.sock' -print -quit)
sw() {
  sudo -u display env XDG_RUNTIME_DIR="$RUNTIME" \
    SWAYSOCK="$SWAY_SOCKET" swaymsg "$@"
}
sw -t get_tree
sw '[app_id="rocks.shy.VacuumTube"] move container to workspace number 2'
sw workspace number 1
# Initiate cast on phone while workspace 1 is active
sw workspace number 2
sw workspace number 1
~~~

Observed sequence: start casting while Chromium is visible (video is
audible but not shown), switch to workspace 2 to view the video, switch
back to workspace 1, pause and resume via the phone. All worked without
reinitializing VacuumTube. The existing Chromium window was retained.
Thus visibility can be controlled independently of player lifecycle.
Closing the last VacuumTube window instead terminates the receiver.
Crash/restart, workspace restoration after reboot, exact focus behavior
on CLI deeplinks and concurrent media remain acceptance tests.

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

## Follow-on integration (MQTT controller prepared)

Keep the existing Chromium/TV/brightness services and MPV for arbitrary
media. Add VacuumTube as an opt-in persistent YouTube receiver, initially
with its own profile and controller, analogous to the independent MPV
service rather than replacing it.

1. The opt-in stage-1 process supervisor runs as display in the graphical
   session, independent of the kiosk control server; acceptance pending.
   Preserve profile data, and in the future controller associate the
   process/cgroup identity with the exact MPRIS service, rediscovering on
   service or process restart.
2. Publish observed playback state (Playing/Paused/Stopped mapped to
   playing/paused/idle), availability and reliable metadata through the
   existing MQTT/HA conventions, without inventing buffering metrics or
   relying on track ID as a unique YouTube ID. Use polling as the reliable
   fallback; expose transport controls once tested.
3. Keep Chromium on workspace 1 and VacuumTube on workspace 2 by default
   (configurable). Expose current workspace and explicit workspace/show
   controls to HA through HTML Display's interface. Do not automatically
   kill VacuumTube, stop its video or couple workspace switching to
   pause/resume. Handle missing windows, restarts and availability safely.
4. HA owns the switching policy: e.g. show VacuumTube on Playing, retain
   it on Paused or return after a configurable HA timeout, and return on
   stable idle. A 2–3 second debounce on natural transitions is a candidate
   automation, not a built-in controller default. Manual switching must
   remain possible. Test behavior during queue transitions, reconnects
   and HA restarts. HA already owns brightness policy; preserve this
   separation of mechanism and policy.
5. Retain the existing audio takeover policy. Native casting is an
   out-of-band start; define exclusive arbitration with MPV so two video
   players cannot mix at equal Takeover priority. Establish safe DIAL
   firewall configuration and validate reconnect after process restart.
6. CLI deeplinks for explicit URLs are a candidate for a later stage;
   test launch, focus, replacement and errors before routing URL requests.

After validation, consider a shared backend coordinator behind the existing
REST port 8081 and MQTT contract ([MPV controller](mpv-controller.md),
[Android remote](../android-url-share/README.md),
[Home Assistant](home-assistant-mpv.md)). Keep default replacement and
replace:false semantics, local-file restrictions and HA-owned brightness.
Home Assistant's built-in MQTT discovery does not support media_player;
use the existing sensor/command or template-media-player pattern if
needed. Preserve MPV by default. The standalone receiver and optional MQTT controller are prepared; the
shared coordinator does not exist yet. Dedicated external Unix IPC would require an upstream
change and is not needed for the initial integration.

### Test and implementation backlog

- [x] Verify native NixOS launch, DIAL casting and temporary firewall.
- [x] Verify Sway workspace switching, start cast while hidden, and phone
  pause/resume with Chromium visible.
- [x] Verify MPRIS PID association and one-second polling on NixOS; check
  service name across cast transitions and process restart.
- [x] Verify existing PipeWire Takeover routing and Squeezelite recovery.
- [ ] Verify simultaneous kiosk MPRIS media, direct transport controls,
  explicit MPRIS stop-to-next-cast, natural completion with autoplay off
  and precise queue-transition timing. Preserve raw logs.
- [ ] Verify CLI deeplinks and replacement.
- [ ] Check concurrent Bluetooth/browser/MPV audio, gain and crash recovery.
- [ ] Verify hardware decoding and performance.
- [x] Prepare pinned standalone fixed-DIAL-port package override and verify
  listener behavior in standalone Node.js tests.
- [x] Prepare opt-in persistent receiver service, scoped firewall options
  and Sway rules; verify launcher in mocked tests.
- [x] Observe boot network race and hidden-startup DIAL 404; command-line
  and Electron background throttling experiments unsuccessful.
- [x] Verify permanent startup visibility helper and cold reboot: brief
  switch, Chromium restored, phone casting audible while hidden; fixed
  DIAL firewall and network startup worked.
- [ ] Exercise startup timeout/manual override on appliance and confirm
  long-term playback reliability.
- [x] Implement optional independent MQTT controller and offline tests.
- [ ] Verify actual MQTT/HA entities, transport, receiver/controller
  restart and competing kiosk MPRIS; add explicit workspace controls
  and test HA-owned switching policy.

## Upstream references

- [VacuumTube 2.1.1 README](https://github.com/shy1132/VacuumTube/blob/v2.1.1/README.md)
- [Application configuration](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/config.js)
- [Main process / command-line parsing](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/index.js)
- [Leanback DIAL and deeplink bridge](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/index.js)
- [DIAL HTTP listener](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/dial/http.js)
- [DIAL discovery](https://github.com/shy1132/VacuumTube/blob/v2.1.1/src/preload/modules/h5vcc/dial/discover.js)
- [Chromium MPRIS service naming](https://github.com/chromium/chromium/blob/main/components/system_media_controls/linux/system_media_controls_linux.cc)
- [Nixpkgs package](https://github.com/NixOS/nixpkgs/blob/nixos-unstable/pkgs/by-name/va/vacuum-tube/package.nix)
- [YouTube autoplay while casting](https://support.google.com/youtube/answer/6327615)
