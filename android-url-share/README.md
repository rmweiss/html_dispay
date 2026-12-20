# Android MPV remote and URL share

Small native Kotlin app for the independent HTML Display MPV controller.
Launching **Share to MPV** normally displays a remote control. Using Android
**Share → Share to MPV** forwards the shared video URL immediately and closes
on success, preserving the existing one-tap workflow.

## Setup

1. Build and install the APK from app/build/outputs/apk/debug/app-debug.apk.
2. Launch Share to MPV, open **Settings**, enter the base address
   **http://html-display:8081** (or the display's LAN IP address) and save.
   Do not include /api/player/play.
3. If Android sharing is unavailable, paste a video link into **Play a video URL**
   on the remote and tap **Play URL**. The URL is sent to the same MPV
   controller and replaces the current video. Submission feedback stays
   visible while the remote continues updating playback status.
4. Use Play/Pause, Stop, −10s, +10s or drag the seek bar while a video plays.
   The app shows the source, state, position, duration and available buffering
   information. Seek requires a known duration.
5. Share a YouTube link using Android's Share menu. With a server configured,
   the video is sent automatically. On HTTP 2xx the app closes; failures show
   an error and enable retry.

Previous versions saved a full endpoint ending in /api/player/play.
The new app migrates that preference to the server base address automatically.
The remote polls GET /api/player about once a second only while it is visible.
Status polling recovers after transient connectivity failures. No MQTT client
or Android background service is added.

### Controller endpoints

| Purpose | Method and endpoint | JSON body |
| --- | --- | --- |
| Status | GET /api/player | none |
| New video (replaces current) | POST /api/player/play | {"source":"https://..."} |
| Pause | POST /api/player/pause | none |
| Resume | POST /api/player/resume | none |
| Stop | POST /api/player/stop | none |
| Seek | POST /api/player/seek | {"position":42.0} |

An accepted request is not proof MPV decoded a frame. Status can be idle,
starting, playing, paused, buffering, stopping or error. Refer to
[MPV controller documentation](../docs/mpv-controller.md).

**Volume is not included.** The existing PipeWire HDMI master volume belongs
to html-display-server and is controlled through MQTT/Home Assistant. This
Android remote uses only the MPV HTTP API on port 8081; it does not affect
the shared volume, WirePlumber priorities, Bluetooth, or Squeezelite.

## Build on Fedora

Requires Java 17, Android SDK 35, make, curl, unzip, sha256sum.
On Fedora 45, enable the Adoptium repository for JDK 17:

    sudo dnf install adoptium-temurin-java-repository
    sudo dnf config-manager setopt adoptium-temurin-java-repository.enabled=1
    sudo dnf --refresh install temurin-17-jdk
    rpm -ql temurin-17-jdk | grep '/bin/java$'

Select the Java 17 JDK without changing the system default (adjust its path
to match the RPM output):

    JAVA_HOME=/usr/lib/jvm/temurin-17-jdk make check

Commands from the android-url-share directory:

    make help            # Show commands
    make test            # JVM tests
    make apk             # Build debug APK
    make check           # Test and build
    make gradle-version  # Pinned Gradle version
    make wrapper         # Optional standard Gradle wrapper
    adb install -r app/build/outputs/apk/debug/app-debug.apk

The Makefile downloads checksum-verified Gradle 8.9 into .gradle-local.
Fedora's system Gradle is not required. This project uses AGP 8.7.3,
Kotlin 2.0.21, Java 17, JUnit 4.13.2 and test-only MockWebServer 4.12.0
and org.json. No emulator is required for JVM tests.

## Developer guide

| File | Responsibility |
| --- | --- |
| MainActivity.kt | Remote and share screens, lifecycle-aware polling, UI commands |
| MpvClient.kt | REST status and transport control, JSON decoding, HTTP errors |
| ServerAddress.kt | Validate host address and migrate saved endpoint |
| HttpPoster.kt | Existing POST helper for shared URL |
| ShareUrl.kt | Extract HTTP(S) URL from shared text |
| AndroidManifest.xml | Launcher/share registration and network permission |
| src/test | JVM tests for URL parsing, HTTP requests, status, commands |

The UI uses standard Android widgets, not Compose. Networking is performed
on a background executor and UI updates on the Android main thread.
No production networking dependencies have been added.

### Manual tests

1. Launch when MPV is idle; controls should be disabled.
2. Paste a YouTube URL into the remote and tap Play URL; verify playback
   starts and that invalid URLs are rejected without contacting the server.
3. Start video elsewhere; ensure remote status updates, then pause, resume,
   seek with ±10s and slider, and stop.
4. Share a YouTube URL and confirm playback starts or replaces the existing
   video and the share screen closes. Check retry when Wi-Fi is disconnected.
5. Upgrade over the old APK and confirm saved address migration.
6. Background the remote; it should stop polling. Resume to refresh state.
7. Confirm Bluetooth, Squeezelite and HDMI volume behavior remain unchanged.

**Security:** Port 8081 serves an unauthenticated controller API. Restrict
access to a trusted LAN; never expose it publicly. Android allows cleartext
HTTP for the local service. Avoid credential-bearing URLs.

For a future browser-sharing variant, HTML Display separately accepts
POST /api/display/url with a JSON url field on port 8080. A second Android
application ID would allow both variants to be installed together.
