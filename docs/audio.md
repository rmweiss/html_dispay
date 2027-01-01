# Audio architecture

> **Status:** The C++ Sendspin reference player (`sendspin-cli` 1.0.1) is the configured background music player. On 2026-12-27/28, manual playback, encrypted pairing, native PipeWire External routing, fast start/stop and short synchronized Spotify, radio and podcast tests succeeded. Packaged service, long-running stability and audio priority/volume acceptance are pending. Earlier Go, Python and Squeezelite observations below are historical evidence.

HTML Display hosts the Chromium kiosk; it does not interpret Scene Composer scenes or mix their sounds. Audio has two nested scopes: Scene Composer mixes sounds *within its browser player*, while PipeWire/WirePlumber is intended to arbitrate *between system audio producers*.

## Scene audio stays inside Chromium

The [Scene Composer audio design](https://github.com/rmweiss/scene_composer/blob/main/docs/audio.md) has an implemented browser mixer and effect-trigger API. Ducking and video soundtrack routing remain future work. It uses one shared browser Web Audio `AudioContext`: source gains feed background and effects buses, then a master gain. Loops, overlapping effects, future ducking/fades, and any future routed video audio belong to that graph. Scene Composer's server owns desired scene state and effect commands; each display's browser produces its own sound, without synchronized playback clocks.

The effect trigger belongs to **Scene Composer**, not HTML Display:

```http
POST /api/scenes/{scene}/instances/{instance}/audio/effects/{effect}/play
Content-Type: application/json

{"volume": 0.8}
```

Acceptance does not mean playback finished or was heard. On reconnect, loops start from the beginning using desired state; a scene reset restores authored defaults. Missing media should produce diagnostics without breaking visuals. Scene Composer calls for an Enable audio control if autoplay is blocked; the unattended kiosk currently uses `--autoplay-policy=no-user-gesture-required`.

Web Audio bus names and gains do **not** become PipeWire roles. At the system boundary, all Chromium playback streams should receive the **Browser** class, even if Chromium exposes several streams. Scene Composer must duck its own background bus when an effect calls for it; WirePlumber sees only Chromium's output stream(s), not individual scene sounds. Arbitrary uploaded HTML can also produce browser audio if its code and assets permit it. See [usage](usage.md) and [deployment](deployment.md).

## System audio priority

The intended appliance policy is:

| Priority | Producer | Behavior |
| --- | --- | --- |
| 40: Takeover | Supervised MPV and optional VacuumTube | Suppresses all lower-priority classes while active |
| 30: Bluetooth | Incoming A2DP playback | Suppresses Browser and External while active |
| 20: Browser | Chromium, including Scene Composer and other pages | Suppresses External while active |
| 10: External | Independent Sendspin player | Audible beside a silent dashboard, slideshow, or other silent page |

Only the highest class **currently producing audio** should be audible. A running Chromium process or a silent page alone must not suppress external audio. Lower-class producers may continue playing while inaudible and become audible again automatically when higher-class audio stops. This is the desired behavior. Earlier tests with Squeezelite confirmed suppression without pausing Music Assistant; playback position continued advancing. Sendspin is intended to behave the same way. Its activity decision follows stream/link lifetime rather than measuring actual sound level. An external player can survive browser navigation because it is independent of the page. Its own service or controller owns its playlist, transport, and volume; HTML Display does not need an `/api/audio` endpoint for Sendspin.

This is an application-level policy, separate from Scene Composer's internal background/effects mixer. An mpv takeover must suppress both browser and external audio. An audio-only mpv item, if supported, keeps Chromium visible while retaining the highest audio priority. See the [mpv concept](mpv-takeover-concept.md) for its separate process/API lifecycle.

## Implemented WirePlumber role-based priority

The [NixOS configuration](../config/nixos/configuration.nix) creates four WirePlumber loopback sinks: `html-display-external` (priority 10), `html-display-browser` (priority 20), `html-display-bluetooth` (priority 30), and `html-display-takeover` (priority 40). All output to the tested HDMI sink. The remaining PipeWire PulseAudio `stream.rules` classifier assigns `chromium` the Browser role, matching `Stream/Output/Audio` to avoid treating Chromium's input client as playback. The C++ Sendspin service uses native PipeWire instead: `PIPEWIRE_PROPS='{ media.role=External }'` and `-o pipewire:html-display-external`. The previous Go-specific PulseAudio rule is no longer needed.

Each stream explicitly targets its role sink. Direct routing to the physical HDMI sink would bypass the role policy. Loopback playback streams use the unused Loopback role and passive output links. Each higher role applies `duck` with `linking.role-based.duck-level = 0.0`, making external playback inaudible without changing Music Assistant's transport or the shared hardware sink volume.

The role component fragment is supplied through `wireplumber.configPackages` as raw SPA-JSON. On WirePlumber 0.5.14, supplying component `requires` through Nix-generated JSON caused a fatal dependency error containing literal quotation marks around `support.export-core`. Preserve the raw fragment's unquoted dependency tokens; do not move these components into JSON-backed `extraConfig`.

### Sendspin: manual validation and remaining tests

On the N100 running NixOS 26.05.16147.048a61b1bf7f, three Sendspin implementations were compared:

| Client | Reported findings |
| --- | --- |
| Go 1.7.0 (Nixpkgs) | Required additional PulseAudio/ALSA library paths. Playback and External routing worked, but after a stream transition the process remained running with repeated zero-valid-sample clock-sync bursts and an established TCP receive queue of 570823 bytes. Restart restored the player. Exact root cause unconfirmed. |
| Python 5.9.0 (Nixpkgs) | ALSA PipeWire plugin with `PIPEWIRE_NODE=html-display-external` and `PIPEWIRE_ALSA='{ media.role=External }'` routed correctly; no reported stall in short tests, but audible lag and slower stopping compared with Web Kiosk. |
| C++ 1.0.1 (upstream release) | Manually patched ELF interpreter/library paths, linked through native PipeWire, paired via PIN with Music Assistant over a direct outgoing connection, fast start/stop. Short grouped Spotify, radio and podcast tests were synchronized without manual delay compensation. Long-running test pending. |

The C++ manual test used `-s 192.168.10.12:8927 -o pipewire:html-display-external` and `PIPEWIRE_PROPS='{ media.role=External }'`. `wpctl status` showed both output channels on the External sink; `wpctl inspect` confirmed `media.role = "External"` and `target.object = "html-display-external"`. HDMI master volume was 75%. The requested C++ node latency was 1470/44100 (33.3 ms), compared with Python's 2048/44100 (46.4 ms); these are not measured end-to-end latency values.

The [package](../config/nixos/modules/sendspin-cpp-package.nix) pins the exact upstream Linux x86-64 release archive and SHA-256 digest, patches it with Nixpkgs' autoPatchelfHook and runs a version smoke test after fixup. It is a binary package for the tested N100, not a source build. The [service module](../config/nixos/modules/sendspin.nix) retains the `sendspin.service` user unit and uses the same native PipeWire output and direct server address. It stores pairing and identity in the display user's private `~/.local/state/sendspin-cli/state`. The service enables `--allow-unpaired` so playback does not require PIN pairing; existing pairing state is retained. The configured server address is unchanged, but an unpaired connection does not authenticate the server's identity. No extra inbound firewall ports, Avahi daemon, graphical player, additional controller or latency tuning are required by this configuration. See [deployment](deployment.md#music-assistant-and-audio) for migrating the manual C++ state.

Remaining acceptance checks:

- [ ] Build the pinned package and activate the user service; confirm startup at boot and that no manual or old player remains.
- [ ] Verify stable identity and playback without mandatory PIN pairing across service restarts, rebuild and reboot; verify reconnection after Music Assistant or network interruption. Select unpaired connection in Music Assistant if prompted.
- [ ] Verify the External role and both actual playback links after reboot and idle/resume; confirm Chromium, Bluetooth, MPV and (if enabled) VacuumTube suppress and restore Sendspin while Music Assistant transport continues.
- [ ] Confirm individual Sendspin volume and mute leave the HDMI master and other playback sources unchanged.
- [ ] Extended grouped playback including track changes, pause/resume, no unexpected silence or player disappearance, and synchronization after local suppression/restoration.
- [ ] Playback survives browser navigation / kiosk restart and recovers after restarting the audio session.

A Web Kiosk information-only view can be controlled separately from Home Assistant; it is not part of the playback service.

### Historical validation with Squeezelite and remaining general limits

The appliance reported NixOS 26.05.10529.c508844df6c2, PipeWire 1.6.6, WirePlumber 0.5.14, and Squeezelite 2.0.0-1563. At that time, independent Music Assistant playback and HDMI profile selection survived reboot. After the corrected role configuration was applied, browser playback suppressed external audio, Music Assistant's playback position continued advancing, and external audio returned when browser playback stopped.

Return after pausing browser audio took multiple seconds. Navigating to another page restored music much faster. This is consistent with Chromium retaining its stream after pause; it is not proof of the exact cause. The current policy does not detect sample-level silence, so an open silent stream can retain priority. No idle-stream tuning or sample-level detector has been implemented.

Post-reboot priority behavior, short Web Audio effects, multiple browser streams, and kiosk failure/restart behavior still need explicit validation. Service independence is configured; surviving a deliberate Sway restart was not reported as tested. MPV is installed, and the Takeover sink exists. MPV is not automatically classified through the existing `pipewire-pulse` stream rules: manual testing showed its stream directed to the physical HDMI sink without a Takeover role when launched with just `--ao=pulse`. Explicit role and sink selection is required.

### Validated MPV Takeover routing (2026-11-14)

On the N100, starting MPV with `PULSE_PROP='media.role=Takeover'`, `--ao=pulse`, and `--audio-device=pulse/html-display-takeover` produced the expected PipeWire graph: MPV in Takeover (priority 30 at the time) and Squeezelite in External (priority 10). Only MPV was audible during video playback; Squeezelite continued playing in Music Assistant and became audible again as soon as MPV exited. This verifies the **MPV > External** path; MPV suppression of simultaneously active Chromium audio and pause/crash behavior still need explicit testing.

The NixOS configuration installs a minimal `html-display-mpv` wrapper to preserve this **working audio baseline**, with no fixed renderer, hardware decoder, YouTube format, caching, fullscreen, or playback-length options:

```sh
html-display-mpv --no-config --fullscreen --keep-open=no \
  --hwdec=vaapi --vo=gpu --gpu-api=opengl \
  'https://www.youtube.com/watch?v=nfsEFdA76mQ'
```

The wrapper sets the `Takeover` role, selects MPV's PulseAudio backend and the `html-display-takeover` sink, then passes all user-supplied MPV arguments through unchanged. It runs as a normal command, **not** a background player service; it must be invoked inside the `display` user's audio and graphical session. The future standalone controller can invoke this wrapper or reproduce its audio settings, while making all other MPV options configurable. Do not assume invoking plain `mpv` will apply the desired priority. Changing audio backend/sink flags may intentionally bypass the tested baseline.

During the successful takeover test, MPV logged one startup audio underrun and 905 dropped frames over 90 seconds; no obvious stuttering was noticed, but video was not closely watched. Earlier native PipeWire/OpenGL testing showed better reported frame delivery. Performance under PulseAudio therefore remains a tuning task, not a reason to alter the tested priority topology prematurely.

### Why suppression rather than Music Assistant pause

Music Assistant remains responsible for playlist, transport, and player volume. Local suppression is the chosen default for background music: it removes an audio/API dependency on the remote server and lets playback continue during interruptions. Pause/resume could later be useful for podcasts or audiobooks, but would require reliable browser activity detection, manual-control ownership tracking, and a decision about group playback. It is not currently implemented.

See [deployment](deployment.md#music-assistant-and-audio) for setup and diagnostics. Future MPV integration must still test Browser → MPV → Browser and all three together, plus explicit pause/stop/crash recovery.

Upstream references: [role policy](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/features.html), [WirePlumber 0.5.14 role-sink example](https://github.com/PipeWire/wireplumber/blob/0.5.14/src/config/wireplumber.conf.d.examples/media-role-nodes.conf), and [PipeWire PulseAudio stream rules](https://docs.pipewire.org/page_module_protocol_pulse.html).


## Bluetooth A2DP speaker (proposed; requires appliance validation)

The N100's Intel Bluetooth 9460/9560 adapter was detected by `lsusb` and
`rfkill`. During an uncommitted `nixos-rebuild test`, enabling BlueZ was
sufficient for a Samsung S24 to pair and play through HDMI in the `display`
user's existing PipeWire session. The stream appeared as
`bluez_input.*` under **Streams**, linked directly to the Samsung HDMI
ports; it bypassed the existing role sinks.

The NixOS configuration now enables BlueZ persistently and adds a Bluetooth
priority sink and `monitor.bluez.rules` node rule. This rule classifies
incoming native BlueZ `Stream/Output/Audio` nodes with
`node.name = ~bluez_input\\..*` as role `Bluetooth` and sets
`target.object = html-display-bluetooth`. This deliberately does **not**
depend on an individual phone MAC or use `pipewire-pulse` stream rules.

The desired priority policy is now:

| Priority | Class | Producer |
| --- | --- | --- |
| 40 | Takeover | Explicit MPV video/audio takeover |
| 30 | Bluetooth | Phone-initiated Bluetooth A2DP playback |
| 20 | Browser | Chromium and Scene Composer |
| 10 | External | Sendspin |

Paired/trusted devices remain in BlueZ's persistent storage under
`/var/lib/bluetooth`. Pairing new devices remains a manual
`bluetoothctl` operation; no new Go service, Home Assistant pairing
interface, or MQTT entities are added. Bluetooth stream volume and HDMI
master volume remain distinct.

**This routing policy has not yet been validated on the physical appliance.**
In particular, even if the WirePlumber rule matches the stream, we need to
verify that the A2DP audio is actually linked through
`html-display-bluetooth`, not directly to HDMI, and that stream/link lifetime
does not keep lower-priority audio suppressed while the phone is paused.

### Appliance acceptance checks

1. Rebuild and confirm `bluetooth.service` is active. The previously paired
   phone should remain paired; manually reconnect if needed. Pairing state
   surviving reboot and automatic reconnection still need verification.
2. In the `display` user environment, run `wpctl status` while playing
   from the phone. Confirm a new `html-display-bluetooth` filter sink and a
   `bluez_input.*` stream linked to its input ports rather than HDMI ports.
3. Start Sendspin, then Bluetooth audio. Only Bluetooth should be audible;
   Music Assistant should continue advancing in the background.
4. Start Chromium audio. Bluetooth should remain audible. Pause Bluetooth;
   Chromium should return, then Sendspin when browser audio ends.
5. Start MPV while Bluetooth plays. Only MPV should be heard. On MPV exit,
   Bluetooth should become audible again if still active.
6. Verify Bluetooth play/pause/resume, disconnect/reconnect, and volume button
   behavior. Test for stale priority after stopping playback.
7. Check logs with `journalctl --user -u wireplumber` under the display
   user session if node creation or link routing fails.

To inspect the appliance audio session from an admin shell:

```sh
uid=$(id -u display)
sudo -u display env XDG_RUNTIME_DIR="/run/user/$uid" wpctl status
```

A role-sink node being present alone is **not** proof of successful routing.
The playback links and audible priority behavior are the acceptance criteria.
