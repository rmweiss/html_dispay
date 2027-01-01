# Kiosk deployment (historical notes)

**Current migration:** See [Git-based NixOS deployment](git-deployment.md) for the proposed Nix-built server and ExLink controller. This page documents the earlier manually installed binary and CEC configuration; its installation instructions are retained for reference, not for new deployments.

## Checked-in NixOS configuration

The [current machine configuration](../config/nixos/configuration.nix) records the supplied `/etc/nixos/configuration.nix` plus the audio changes tested during appliance setup. It configures an N100 appliance with Sway launching Chromium, the Go server as a systemd service, PipeWire/WirePlumber audio, Intel media acceleration, and an `html-display` state directory. It is a record of the working setup, not a complete NixOS installation.

It imports `./hardware-configuration.nix`, which is generated for the machine and is **not** in this repository. The Go binary must also be built and installed at `/opt/html-display/html-display-server`; the NixOS file does not build or package it. Review paths and machine-specific settings before using the file on another host.

The configuration enables OpenSSH with password authentication and `PermitRootLogin = "yes"`, as used on this LAN appliance. It opens the SSH firewall port and TCP 8080. The Go server listens on all interfaces on port 8080; keep network exposure within the intended trusted LAN. Chromium's CDP port 9222 is used locally and is not opened in the NixOS firewall. The config starts Chromium with `--remote-debugging-port=9222`; the Go server connects to `127.0.0.1:9222`.

## Kiosk VT ownership and rebuild safety (do not remove)

**Why this matters:** This appliance launches Sway directly through `html-display-sway.service` on `/dev/tty1`, rather than through a conventional display manager. The Sway unit explicitly `Conflicts=` with `getty@tty1.service`. The HTML Display Go server has `Requires=` and `PartOf=` relationships with Sway. If systemd starts the tty1 login prompt, it can stop Sway and consequently stop the Go server. During troubleshooting on October 21, 2026, `nixos-rebuild switch` reported starting `getty@tty1.service`, after which **both kiosk services were inactive** and the local display showed a text console.

**Required settings** in [configuration.nix](../config/nixos/configuration.nix):

```nix
# tty1 is exclusively owned by Sway.
systemd.services."getty@tty1".enable = false;
systemd.services."autovt@tty1".enable = false;

# Do not interrupt the kiosk for routine NixOS unit changes.
systemd.services.html-display-sway.restartIfChanged = false;
systemd.services.html-display-server.restartIfChanged = false;
```

Keep the Sway unit's `TTYPath = "/dev/tty1"` and `conflicts = [ "getty@tty1.service" ];` consistent with this policy. The active `graphical.target` and `multi-user.target` were not the cause; moving Sway between targets was **not** the verified solution. Disabling tty1 getty/autovt together with preserving both kiosk services was tested successfully with `nixos-rebuild switch`: Sway and server were both `active`, getty was `inactive`, and NixOS no longer started `getty@tty1.service`.

**Tradeoff:** `restartIfChanged = false` prevents routine NixOS activation from automatically restarting these units when their definitions change. Changes to the Sway unit, Chromium startup options, or server unit may require an explicit controlled restart (or reboot). It does not turn off their `serviceConfig.Restart = "always"` crash recovery. It also does not prevent stops requested by other systemd dependencies. Keep other virtual terminals or SSH available for administration.

**Regression check after changing NixOS services:**

```sh
sudo nixos-rebuild dry-activate
sudo nixos-rebuild switch
systemctl is-active html-display-sway html-display-server
systemctl is-active getty@tty1.service
```

Expected: `active`, `active`, `inactive`. Neither kiosk unit should be stopped during a routine switch, and getty should not start on tty1. If the console reappears, inspect `journalctl -b -u html-display-sway -u html-display-server -u getty@tty1` and the rebuild's activation messages before changing the target or dependency layout. A full reboot with these particular settings had not yet been reported as tested when this note was written.

## TV power and HDMI-CEC

The optional [CEC module](../config/nixos/modules/cec.nix) uses the Pulse-Eight USB-CEC Adapter v2, detected on this machine as `/dev/serial/by-id/usb-Pulse-Eight_USB-CEC_Adapter_v2_r8-if00`. It uses libCEC and does **not** require a kernel `/dev/cecX` device; the separate Intel DisplayPort CEC interface was detected but did not successfully communicate with the TV.

The module installs `display-tv` with commands `on`, `off`, `status`, `active`, `scan`, `volume-up`, `volume-down`, `mute`, and `volume-status`. For example:

```sh
display-tv off
display-tv on
display-tv status
```

The administrator needs membership in `dialout` for the USB serial device; the module adds that group to `admin`. Log out and back in after enabling it. The command is independent of the browser, REST server and Sendspin; no TV endpoints have been added to the Go API.

A separate `display-tv-boot.service` sends `on 0` once during boot. It waits up to 20 seconds for the Pulse-Eight USB serial device to appear; if unavailable, the service fails and logs the reason without making the kiosk or audio services depend on it. Inspect with `systemctl status display-tv-boot.service` and `journalctl -b -u display-tv-boot.service`.

A systemd `system-sleep` hook sends `standby 0` before system suspend and `on 0` after resume, with a two-second post-resume delay and ten-second command timeout. This is a **best-effort policy**, not a way to wake the N100 from the TV. Power control via the Pulse-Eight adapter was manually reported working; the suspend/resume hook has **not yet been tested** on the appliance. Hooks run as root, and the timeout prevents an unresponsive adapter from indefinitely blocking the sleep transition. The hook does not act on reboot, shutdown, or Chromium restarts; boot-time power-on is handled by the separate service. Neither mechanism automatically powers down the TV at shutdown.

CEC volume status may return `7f` (unknown) when the TV uses built-in speakers, as observed here. The intended audio design is to keep the TV's speaker volume at a fixed level and adjust Linux/PipeWire audio output instead. CEC volume commands remain available as optional controls.

To apply, install the [checked-in machine config](../config/nixos/configuration.nix) at `/etc/nixos/configuration.nix`, the CEC module at `/etc/nixos/modules/cec.nix`, and run `sudo nixos-rebuild switch`. Check the USB device symlink on other machines and change `cecDevice` accordingly. Test `display-tv off` / `display-tv on`, then `sudo systemctl start display-tv-boot.service` to test boot-time wake without rebooting. Test `systemctl suspend` separately. The boot service has not yet been tested on the appliance.

## Build and startup

Build the Go 1.24 module:

```sh
CGO_ENABLED=0 go build -o html-display-server .
```

Install that binary at `/opt/html-display/html-display-server` as expected by the checked-in unit. The unit uses `StateDirectory = "html-display";` to manage `/var/lib/html-display`, which holds the latest uploaded HTML document. It requires and starts after `html-display-sway.service`, and a Sway restart also restarts the controller. The Go process still exits if CDP or the kiosk page target is not ready when it first connects; systemd's restart policy retries the process. After the HTTP listener starts, the controller waits three seconds to allow a retained MQTT URL to arrive, then displays the default landing page only if Chromium is still on the black startup page. Existing remote content is not overwritten on a server restart. The systemd dependency relationships and tty1 protection remain unchanged.

Sway starts Chromium at `file:///etc/html-display/startup.html`, a locally available black page, in kiosk mode with XWayland (`--ozone-platform=x11`) and a volatile profile under `/run/html-display/chromium`. It hides the pointer after two seconds of inactivity. Chromium uses `--autoplay-policy=no-user-gesture-required`; PipeWire/WirePlumber selects the tested card's HDMI stereo profile and prefers HDMI/DisplayPort sinks. The notes for this machine report working browser audio and N100 hardware decoding for H.264 and AV1. Those observations depend on the connected hardware and were not re-tested as part of this documentation change.

`system.stateVersion = "26.05"` is the installation compatibility setting. The machine reported NixOS 26.05.10529.c508844df6c2 during the audio setup; do not change stateVersion during normal upgrades.

## Music Assistant and audio

Sendspin runs as the independent `sendspin.service` systemd user unit using the C++ reference player. The [local Nix package](../config/nixos/modules/sendspin-cpp-package.nix) pins the tested upstream 1.0.1 x86-64 release and verifies its SHA-256 hash; autoPatchelfHook supplies the ELF interpreter and required libraries. The package is purposely a binary redistribution, not a source build. A version smoke check runs after fixup. The [service module](../config/nixos/modules/sendspin.nix) adds the executable to the system path and starts it as the lingering `display` user, independent of Sway and the Go controller.

The service connects **outgoing** to Music Assistant at `192.168.10.12:8927`, as in the successful manual test. Change this address in the module if the server moves. It does not advertise or require an inbound listener, so the former module's TCP 8927 and UDP 5353 firewall openings have been removed; other firewall settings remain unchanged. The Avahi compatibility library is linked by the upstream binary, but direct connection does not require an Avahi daemon.

Playback goes directly through native PipeWire using `-o pipewire:html-display-external` and `PIPEWIRE_PROPS='{ media.role=External }'`. It uses normal software volume control, default buffering and no manual latency compensation. The player is named `html-display` and uses `--allow-unpaired` to permit playback without PIN pairing. Existing pairing information is retained. This is a deliberate convenience trade-off for the configured LAN server: the direct server address limits where the client connects but does not authenticate an unpaired server. The systemd user unit creates a private state directory (normally `/home/display/.local/state/sendspin-cli`); its `state` file contains identity and sensitive pairing material. Keep it out of Git and do not print its contents.

### Standalone package build

From the repository checkout, before changing the live configuration:

```sh
nix-build --no-out-link -E 'with import <nixpkgs> {}; callPackage ./config/nixos/modules/sendspin-cpp-package.nix {}'
```

The install check runs the binary's `--version` without requiring an audio device or server. The appliance build has not yet been verified.

### Migrating from the manual C++ test

1. Stop the foreground C++ player with Ctrl+C, and stop any Python test player. Make sure the former Go user service is stopped before reusing the unit name. Do not run two instances using the same C++ identity.
2. If you want to retain the test player's existing pairing, copy the private state file **before** activating the new service. This does not touch the old Go configuration; it can be used for rollback. Run as an administrator:

```sh
display_uid=$(id -u display)
sudo -u display env XDG_RUNTIME_DIR="/run/user/$display_uid" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$display_uid/bus" \
  systemctl --user stop sendspin.service

sudo -H -u display sh -c '
  set -eu
  src="$HOME/.local/state/sendspin-cpp-test/state"
  dst="$HOME/.local/state/sendspin-cli"
  install -d -m 0700 "$dst"
  if [ -f "$src" ] && [ ! -e "$dst/state" ]; then
    install -m 0600 "$src" "$dst/state"
    echo "C++ test identity and pairing copied"
  else
    echo "No test state found, or permanent state already exists; nothing overwritten"
  fi
'
```

These paths assume the standard user state root (`~/.local/state`), as on the test appliance. If the permanent state already exists, do not overwrite it; decide which identity to keep. If no test state exists, the new player can connect without pairing, or be paired normally if desired.

3. Apply the configuration with the normal [Git deployment](git-deployment.md#routine-deployment) workflow. Use `nixos-rebuild test` first if you want to activate without setting the next boot default. Check the user unit and its logs; restart it explicitly if it did not start on activation.
4. Confirm the C++ player appears in Music Assistant (rename the existing player there if the friendly name is cached). If Music Assistant asks to pair, select its unpaired connection option if offered. If a paired connection is preferred, obtain the PIN from the service logs or the local control socket. Verify playback and stable identity through restart. Update affected groups, Home Assistant automations and Web Kiosk selections if necessary; only remove obsolete Go/Python/Squeezelite player entries after validation.
5. Complete the [acceptance checklist](audio.md#sendspin-manual-validation-and-remaining-tests). Old temporary firewall rules should no longer be necessary; do not flush unrelated rules.

Rollback is available through the previous NixOS generation or previous Git revision followed by a rebuild. The Go config and C++ test state are intentionally left intact.

For service status and local player diagnostics from an admin shell:

```sh
display_uid=$(id -u display)
sudo -u display env XDG_RUNTIME_DIR="/run/user/$display_uid" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$display_uid/bus" \
  systemctl --user status sendspin.service --no-pager

sudo -H -u display env XDG_RUNTIME_DIR="/run/user/$display_uid" \
  sendspin-cli status
```

The local player status can include pairing information; do not share PINs or secrets. The previous Go service used the same unit name, so confirm the executable is `sendspin-cli`, not `sendspin-go`.

The tested card is `alsa_card.pci-0000_00_1f.3`, with profile `output:hdmi-stereo` and sink `alsa_output.pci-0000_00_1f.3.hdmi-stereo`. These identifiers appear in the profile preference and role output configuration; review both when changing hardware or HDMI connectors. Sink `priority.session` alone did not select the HDMI card profile. Profile restoration alone also did not retain HDMI across reboot. Explicit profile preference with restoration disabled did.

The [audio policy](audio.md) maintains four existing priority classes: Takeover > Bluetooth > Browser > External. Sendspin occupies External. Music Assistant should keep playing while external sound is suppressed; this behavior was verified with Squeezelite and remains to be confirmed with Sendspin. Earlier tests found that recovery after browser pause could take several seconds.

### Applying the configuration

Install the configuration at the path actually used by the rebuild, normally `/etc/nixos/configuration.nix`, together with the existing machine-generated hardware configuration. Uploading it to another directory does not change the running configuration.

```sh
sudo nixos-rebuild switch
sudo reboot
```

Reboot after first adding the audio group so the user manager picks up membership. Later role-policy edits can be applied by restarting WirePlumber, pipewire-pulse, and Sendspin; recreate Chromium playback streams too. Audio service restarts interrupt browser audio.

### Diagnostics

Run audio commands against the **display** session, even when logged in as admin or root. A bare `wpctl status` from admin inspects admin's separate instance and can start that instance through socket activation.

```sh
display_uid=$(id -u display)
sudo -u display env \
  XDG_RUNTIME_DIR="/run/user/$display_uid" \
  wpctl status

sudo -u display env \
  XDG_RUNTIME_DIR="/run/user/$display_uid" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$display_uid/bus" \
  systemctl --user status sendspin pipewire-pulse wireplumber --no-pager -l

sudo journalctl _UID="$display_uid" -b \
  _SYSTEMD_USER_UNIT=sendspin.service \
  _SYSTEMD_USER_UNIT=wireplumber.service \
  _SYSTEMD_USER_UNIT=pipewire-pulse.service \
  -n 100 --no-pager
```

Expected routing is Sendspin → External role sink → HDMI and Chromium → Browser role sink → HDMI. Use current IDs from `wpctl status` for `wpctl inspect ID`; IDs change across restarts. To inspect card profiles, run `pw-cli enum-params CARD_ID EnumProfile` with the same display runtime environment.

- **Dummy Output / no card:** check `id display`, device permissions under `/dev/snd`, session state, and WirePlumber logs. Lingering alone does not grant hardware access.
- **Analog output:** inspect card profiles and confirm the deployed profile preference matches the card. The manual test used `wpctl set-profile CARD_ID 4`; index 4 was HDMI on this device, not a portable constant.
- **Player absent in Music Assistant:** check Sendspin service/logs, the direct server address and outgoing TCP 8927 reachability, Music Assistant's Sendspin support and pairing state. Audio-output initialization failure can prevent the player from connecting.
- **WirePlumber dependency error mentioning quoted support.export-core:** retain the raw SPA-JSON component fragment in `configPackages`. After correcting it, use `systemctl --user reset-failed wireplumber.service sendspin.service` in the display session before restarting.
- **Delayed return of music:** compare browser pause with navigation to a silent page. The observed difference suggests retained browser stream lifetime; changing Music Assistant transport does not solve activity detection.
- **Sendspin output missing:** run `sendspin-cli -l` as the `display` user with its `XDG_RUNTIME_DIR`. Verify native PipeWire is available and `html-display-external` appears. Inspect the active playback node for the External role and its target; do not fall back to the physical HDMI output.

Validate independent playback after reboot, priority recovery, short effects, multiple browser streams, volume isolation, synchronization and deliberate kiosk restart separately. See the [Sendspin acceptance checklist](audio.md#sendspin-manual-validation-and-remaining-tests) for what has and has not been tested.
