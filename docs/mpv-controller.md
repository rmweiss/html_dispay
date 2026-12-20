# Independent MPV playback controller

**Implementation:** `config/nixos/modules/html-display-mpv-src/` (Go), with the
NixOS module at `config/nixos/modules/mpv.nix`. The controller has been
successfully run as a systemd service on the N100 appliance: fullscreen playback
and return to Chromium at end of file, automatic Squeezelite audio restoration,
HTTP controls, MQTT/Home Assistant states, cache metrics, and the minimal web
form have been reported working. The **replacement behavior described below is
introduced by PR #33 and still requires appliance validation**.

The controller is intentionally **independent** of `html-display-server`,
the Chromium kiosk, and the Samsung TV/ExLink service. Chromium keeps running
under the temporary fullscreen MPV window. The controller starts one MPV
process at a time and uses the `html-display-mpv` audio wrapper.

## Deployment and configuration

The NixOS module is imported from `configuration.nix` and is disabled by
default in the repository; enable it explicitly on the appliance:

```nix
services.htmlDisplayMPV = {
  enable = true;
  httpListen = "127.0.0.1:8081";
  mqttBroker = "tcp://192.168.10.12:1883";
  mqttPrefix = "html-display/mpv";
  localRoots = [ "/home/display/Videos" ];
};
```

With the configuration checked out at `/etc/nixos/html_dispay`, rebuild and
inspect the service:

```sh
cd /etc/nixos/html_dispay
git pull
sudo nixos-rebuild build
sudo nixos-rebuild switch
systemctl status html-display-mpv-controller --no-pager
journalctl -u html-display-mpv-controller -n 80 --no-pager
curl -s http://127.0.0.1:8081/health
```

The unit is `html-display-mpv-controller.service`, runs as `display`, starts
with systemd, sets the Wayland/Intel VA-API environment and a PATH containing
`yt-dlp`, `deno` and `ffmpeg`. MPV is terminated when the controller stops;
systemd also owns the service cgroup. Video playback does not resume
automatically after a reboot.

The default HTTP bind is **loopback-only**. For a trusted LAN, explicitly set
`services.htmlDisplayMPV.httpListen = "0.0.0.0:8081";` and permit TCP port
8081 in the NixOS firewall *in addition to* port 8080. This exposes the
**entire unauthenticated MPV API**; use a trusted network or an authenticated
proxy. To keep loopback binding, access it from another machine using:

```sh
ssh -L 8081:127.0.0.1:8081 admin@html-display
```

## Web interface

Open `http://127.0.0.1:8081/` (or `http://html-display:8081/` if explicitly
LAN-enabled). The embedded web page has a video URL input, Play and Stop
buttons, current state, and error messages. It is served from the controller
itself, with no extra server or frontend dependencies. **After PR #33, submitting
a URL replaces any currently playing video**; no separate Stop is needed.
The form accepts HTTP/HTTPS URLs (local files are available through the API).

## REST API

| Method | Endpoint | Operation |
| --- | --- | --- |
| GET | `/health` | Process health: `{"status":"ok"}` |
| GET | `/api/player` | Playback state and media/cache information |
| POST | `/api/player/play` | Start video or replace existing one by default |
| POST | `/api/player/pause` | Pause |
| POST | `/api/player/resume` | Resume |
| POST | `/api/player/seek` | Seek to absolute position |
| POST | `/api/player/stop` | Stop playback |

Example commands:

```sh
curl -s -X POST http://127.0.0.1:8081/api/player/play \
  -H 'Content-Type: application/json' \
  -d '{"source":"https://www.youtube.com/watch?v=nfsEFdA76mQ"}'
curl -s http://127.0.0.1:8081/api/player
curl -s -X POST http://127.0.0.1:8081/api/player/pause
curl -s -X POST http://127.0.0.1:8081/api/player/resume
curl -s -X POST http://127.0.0.1:8081/api/player/seek \
  -H 'Content-Type: application/json' \
  -d '{"position":60}'
curl -s -X POST http://127.0.0.1:8081/api/player/stop
```

### Replacing an active video (PR #33)

On `POST /api/player/play` the optional Boolean field `replace` defaults to
`true`. A new valid source causes the old MPV process to stop; the controller
waits for it to exit **before** starting the replacement. The same default
applies to the website and the MQTT `source/set` command.

To **refuse** a new video while another is active:

```sh
curl -i -X POST http://127.0.0.1:8081/api/player/play \
  -H 'Content-Type: application/json' \
  -d '{"source":"https://example.com/other.mp4","replace":false}'
```

When busy this returns **HTTP 409**, without stopping the existing video.
Invalid replacement sources also leave playback untouched. If the old process
doesn't exit within five seconds, replacement returns **HTTP 503** rather than
starting an overlapping MPV. Concurrent play/replace/stop operations are
serialized. There is still no playlist or queue.

### Status and failures

`GET /api/player` returns a JSON snapshot with `state`, `source`,
`position` and `duration` (seconds), nullable `buffer_percent` and
`buffer_seconds`, and an optional `error`.

States: `idle`, `starting`, `playing`, `paused`, `buffering`,
`stopping`, `error`. These are sampled about once per second; brief buffering
may not be visible. `buffer_percent` means cache refill progress rather than
fraction of the entire video downloaded, and buffered seconds may be unknown.

A nonzero MPV exit retains the attempted source and last playback information
with an error for diagnostics. If the JSON IPC socket doesn't become available
within 15 seconds, the controller terminates the process and records a timeout.
This tests IPC readiness, **not** network/download readiness. A clean MPV exit
after a failed media load is not always distinguishable from normal EOF.

Local media requests require absolute paths to regular files within configured
`localRoots` (symlinks are resolved). URL requests must be HTTP(S) and must not
contain embedded credentials. URL **destinations** are not allowlisted: do not
expose playback submission to untrusted users. A 200 response confirms request
acceptance, not that a video frame was rendered.

## MQTT and Home Assistant

The daemon connects to the existing MQTT broker using TCP MQTT 3.1.1/QoS 0,
without broker authentication or TLS. Published statuses are retained:

| Topic | Value |
| --- | --- |
| `html-display/mpv/playback/state` | Playback state listed above |
| `html-display/mpv/source/state` | Current or last failed URL/path |
| `html-display/mpv/position/state` | Seconds |
| `html-display/mpv/duration/state` | Seconds |
| `html-display/mpv/buffer/state` | Refill percentage or empty if unknown |
| `html-display/mpv/buffer_seconds/state` | Approximate seconds or empty |
| `html-display/mpv/error/state` | Last error, or empty |
| `html-display/mpv/availability` | Online/offline (MQTT Last Will) |

Command topics (publish non-retained messages):

| Topic | Payload |
| --- | --- |
| `html-display/mpv/source/set` | URL or allowed local path; replaces current item by default (PR #33) |
| `html-display/mpv/playback/set` | `pause`, `resume`, `play` (resume), `stop` |
| `html-display/mpv/seek/set` | Absolute position in seconds |

MQTT Discovery creates playback/source/position/duration/cache/error sensors
and the `video_active` binary sensor. `video_active` remains on throughout
`starting`, `playing`, `paused`, `buffering` and `stopping`, suitable
for a Home Assistant brightness override. The controller does **not** modify
TV brightness. For a Home Assistant media-player entity, see the
[Template media-player guide](home-assistant-mpv.md); native MQTT media-player
discovery is not supported by the built-in MQTT integration.

## MPV options and sound

NixOS `services.htmlDisplayMPV.mpvOptions` controls fullscreen, renderer,
VA-API hardware decode, 1080p YouTube format, cache policy and initial MPV
volume (`--volume=60` at the time of writing). Adjust these with the NixOS
configuration; arbitrary MPV options cannot be supplied per REST request.

The `html-display-mpv` wrapper fixes `PULSE_PROP=media.role=Takeover`,
`--ao=pulse` and `--audio-device=pulse/html-display-takeover`.
WirePlumber roles have priorities **External 10** (Squeezelite),
**Browser 20** (Chromium), and **Takeover 30** (MPV). During MPV audio
playback the lower-priority streams become inaudible, without stopping their
players; Squeezelite becomes audible again after the video ends. This was
verified on the N100. Audio-only MPV without fullscreen is not an implemented
controller mode.

## Validation remaining

- Confirm PR #33 replacement and `replace:false` on the N100 after deployment.
- Confirm normal playing/paused/idle MQTT transitions and cache metrics continue
  to work after the upgrade.
- Re-test failed URL behavior, restart while video plays, browser-audio
  suppression, Sway restart and MQTT broker reconnection; these are not all
  confirmed on the appliance.
- Investigate MPV startup underrun or dropped-frame reports only if observable
  playback issues occur.

For architecture and historical context, see [audio](audio.md) and the
[original MPV takeover proposal](mpv-takeover-concept.md).
