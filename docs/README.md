# HTML Display documentation

HTML Display consists of a Chromium kiosk control server plus independent TV, audio and MPV playback services. The browser server accepts a URL or complete HTML document; the MPV controller temporarily displays fullscreen video without replacing the browser's persistent page.

- [Using the display](usage.md) — endpoints, examples, and current behavior
- [Samsung Frame ExLink command reference](exlink.md) — serial protocol, tested commands, status queries, `tvctl`, and Home Assistant integration
- [Backlight and deep-standby recovery](brightness.md) — observed frozen-backlight fault, diagnostics, and verified ExLink recovery
- [Earlier HDMI-CEC integration](deployment.md#tv-power-and-hdmi-cec) — historical Pulse-Eight setup and suspend/resume notes
- [Git-based NixOS deployment](git-deployment.md) — migration and routine `git pull` / `nixos-rebuild switch` workflow
- [Earlier kiosk deployment](deployment.md) — historical setup and tested tty1 precautions
- [Audio and Scene Composer](audio.md) — Music Assistant/Squeezelite, Chromium, MPV Takeover priority and audio limitations
- [Independent MPV controller](mpv-controller.md) — deployed playback architecture, REST/MQTT API, web form, replacement behavior and validation
- [Home Assistant MPV integration](home-assistant-mpv.md) — optional Template media-player setup using the existing MQTT topics
- [Temporary mpv takeover: original proposal](mpv-takeover-concept.md) — historical design sketch, superseded by the independent controller
- [Plans and open questions](roadmap.md) — desired behavior that the current Go code does not implement

The [repository README](../README.md) is the quick start. These pages describe the current code unless a section explicitly says **Planned**. The project-wide [HTML Display design document](https://docs.google.com/document/d/1A4dgv5Gr0XnCopPfRQsLVq9IHdqAgYk8Yn513VgB0mo/edit) marks itself outdated and directs readers to the repository documentation. These pages record current behavior, reported appliance validation, and remaining proposals.
