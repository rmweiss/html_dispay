# Workspace control

The existing HTML Display Go server exposes the focused Sway workspace and a
workspace selector on the existing Home Assistant MQTT device. It does not
start, stop, pause or move applications. Home Assistant owns any automatic
switching policy; the independent VacuumTube and MPV controllers are unchanged.

## Configuration

The NixOS server runs swaymsg as the display user. By default the selector
contains Chromium (workspace 1), plus VacuumTube (its configured workspace,
normally 2) if the persistent receiver is enabled. Override the list if desired:

```nix
services.htmlDisplayWorkspace.options = [
  { number = 1; label = "Chromium"; }
  { number = 2; label = "VacuumTube"; }
  { number = 3; label = "Other"; }
];
```

Numbers and labels must be unique; numbers must be positive and labels
nonempty, with no surrounding whitespace. The label None is reserved for
an unknown selection. Outside NixOS, use -workspace-backend /path/to/swaymsg
and -workspace-options with the same JSON list. An empty backend disables
the integration (the default for a standalone Go server).

## MQTT / Home Assistant

| Topic | Payload | Retained |
| --- | --- | --- |
| html-display/workspace/set | configured label, e.g. VacuumTube | no |
| html-display/workspace/selection | configured label, or None if not configured | yes |
| html-display/workspace/current | actual focused workspace name (e.g. 1, 2, 3, or a named workspace) | yes |
| html-display/workspace/availability | online or offline | yes |

The select is **Workspace** and the sensor is **Current Workspace** on the
HTML Display device. Both report unavailable if Sway IPC cannot be queried.
MQTT uses a last will for the availability topic on unexpected disconnect.
The selector is not optimistic: it receives confirmed state from Sway.
A workspace outside the configured list sets the selector to unknown, but
the sensor still reports its real name and selecting a known option works.

The server reads Sway roughly every second and republishes periodically
and on reconnect. It resolves the active socket as the display user, refusing
ambiguous sessions. A command can create an empty workspace if the expected
application is not running, just like a manual Sway command.
It ignores retained commands on subscription and does not restore or switch
workspaces on startup or MQTT reconnect. Keep the MQTT broker on a trusted
network, as for the other HTML Display commands.

## Administrative shortcut

The appliance configuration installs `sw`, a wrapper for `swaymsg` that
runs as the display user (using sudo when called by root or another authorized
user) and locates the active Sway IPC socket. It works from SSH without
manually exporting SWAYSOCK or XDG_RUNTIME_DIR. It refuses to run if zero or
multiple live compositor sockets are found.

```sh
sw -t get_workspaces
sw -t get_tree
sw workspace number 2
sw workspace number 1
```

## Troubleshooting a missing selector option

If Home Assistant only offers Chromium, inspect the evaluated configuration:

```sh
nixos-option services.htmlDisplayVacuumTube.enable
nixos-option services.htmlDisplayWorkspace.options
systemctl show html-display-server -p ExecStart --value
```

If the receiver is enabled, the default workspace options should contain
both Chromium and VacuumTube. If the evaluated options and running ExecStart
are correct, inspect the MQTT discovery payload on
`homeassistant/device/html-display/config` (component `cmps.workspace.options`).
Restart html-display-server to republish discovery if necessary. An explicit
override of services.htmlDisplayWorkspace.options replaces the defaults.

## Appliance verification

1. Merge and pull the change, run nixos-rebuild build, then nixos-rebuild switch.
2. In Home Assistant find Workspace and Current Workspace on the HTML Display
   device. With VacuumTube enabled, choose VacuumTube, then Chromium.
3. Manually run sw workspace number 2 and sw workspace number 1 in the existing
   Sway session. Both entities should follow the actual focus within a few seconds.
4. Switch to an unconfigured workspace (e.g. 3): Current Workspace should show
   3, Workspace should be unknown, and selecting Chromium should return to 1.
5. Restart html-display-server while on workspace 2: the display should remain
   on workspace 2 and both entities should recover. Reconnect MQTT and repeat.
6. Cast a video while on workspace 1: sound should continue without an automatic
   workspace switch. Select VacuumTube to show it; select Chromium to hide it.
   Playback state and audio routing remain independent.
7. Only after this passes, create Home Assistant automations choosing when
   to show the receiver and when to return to Chromium.

The VacuumTube startup-only workaround may briefly show its workspace while
DIAL is initializing. The workspace entities intentionally follow real focus,
including that temporary switch if observed by the poll. It is not an automatic
playback policy.
