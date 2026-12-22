# HTML Display documentation

HTML Display is a small Go control server for an existing Chromium kiosk tab. It accepts a URL or a complete HTML document over the local network and replaces the visible page.

- [Using the display](usage.md) — endpoints, examples, and current behavior
- [Samsung Frame ExLink command reference](exlink.md) — serial protocol, tested commands, status queries, `tvctl`, and Home Assistant integration
- [Backlight and deep-standby recovery](brightness.md) — observed frozen-backlight fault, diagnostics, and verified ExLink recovery
- [Earlier HDMI-CEC integration](deployment.md#tv-power-and-hdmi-cec) — historical Pulse-Eight setup and suspend/resume notes
- [Git-based NixOS deployment](git-deployment.md) — migration and routine `git pull` / `nixos-rebuild switch` workflow
- [Earlier kiosk deployment](deployment.md) — historical setup and tested tty1 precautions
- [Audio and Scene Composer](audio.md) — working Music Assistant/Squeezelite integration, browser priority, limitations, and planned mpv takeover
- [MPV controller](mpv-controller.md) — independent video playback, REST/MQTT, and deployment notes
- [Temporary MPV takeover: first concept](mpv-takeover-concept.md) — historical design proposal
- [VacuumTube evaluation](vacuumtube.md) — standalone YouTube receiver tests, persistent service, DIAL and audio routing
- [VacuumTube MQTT controller](vacuumtube-mqtt.md) — MPRIS identity, MQTT/HA entities and deployment tests
- [Workspace control](workspace.md) — generic Home Assistant workspace selector and focused workspace sensor
- [Plans and open questions](roadmap.md) — desired behavior that the current Go code does not implement

The [repository README](../README.md) is the quick start. These pages describe the current code unless a section explicitly says **Planned**. The project-wide [HTML Display design document](https://docs.google.com/document/d/1A4dgv5Gr0XnCopPfRQsLVq9IHdqAgYk8Yn513VgB0mo/edit) marks itself outdated and directs readers to the repository documentation. These pages record current behavior, reported appliance validation, and remaining proposals.
