# HTML Display

Minimal Go control server for a dedicated Chromium kiosk display.

See the [documentation](docs/README.md) for current behavior, deployment notes, and planned work.

## Independent MPV video playback

The N100 also runs a separate Go MPV controller (HTTP port 8081) for temporary
fullscreen video playback. It keeps the Chromium page running underneath, uses
the highest-priority PipeWire/WirePlumber Takeover audio role, and restores
background Squeezelite playback after video exit. The controller provides a
minimal web form, REST playback controls and MQTT/Home Assistant state.
See the [current MPV controller documentation](docs/mpv-controller.md) for
deployment, commands and the replacement-by-default behavior introduced in
PR #33. This is **separate** from the Chromium display API on port 8080.

## Pages

- `GET /` shows an informational landing/status page
- `GET /control` shows a separate control form for sending a URL or HTML file
- the control form uses only vanilla JavaScript and the same REST API exposed to other clients

The landing page intentionally does **not** contain the control form.

## API endpoints

- `POST /api/display/url` with JSON containing a `url`
- `POST /api/display/html` with the complete HTML document as the raw request body
- `GET /display/content` serves the current HTML document

API errors are returned as plain text with the HTTP status plus links/addresses for the control page and both display endpoints.

Uploaded HTML is stored at:

```text
/var/lib/html-display/current.html
```

The file is replaced atomically through a temporary file and rename. Only the current document is retained.

By default, the server attaches to an existing Chromium instance through CDP on `127.0.0.1:9222`, which is the appliance mode used on the display machine.

For local development, the server can instead launch and control its own windowed Chromium instance:

```bash
go run . --launch-browser
```

or, with a built binary:

```bash
./html-display-server --launch-browser
```

In this mode Chromium is launched through chromedp, is not fullscreen/kiosked, and opens the local landing page after the HTTP server starts. The default mode remains unchanged so a missing kiosk browser is still treated as an error on the appliance.


## Examples

Display a URL:

```bash
curl -X POST http://html-display:8080/api/display/url \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com"}'
```

Display an HTML file:

```bash
curl -X POST http://html-display:8080/api/display/html \
  -H 'Content-Type: text/html; charset=utf-8' \
  --data-binary @page.html
```

## Local development note

The browser launch mode only changes how Chromium is started. HTML uploads still use the normal persistent path `/var/lib/html-display/current.html`, so that directory must exist and be writable if you want to test HTML uploads outside the NixOS service environment.

## Build

```bash
CGO_ENABLED=0 go build -o html-display-server .
```

The binary is intended to be installed at:

```text
/opt/html-display/html-display-server
```

On NixOS/systemd, the persistent state directory can be managed with:

```nix
StateDirectory = "html-display";
```

which creates and manages `/var/lib/html-display` for the service.
