# Android URL Share Forwarder — first variant: Share to MPV

Small native Kotlin Android app. From YouTube on your phone, choose
**Share → Share to MPV**. The app forwards the HTTP(S) link in a JSON POST to
a configured endpoint. It does not interpret YouTube links, play media, or
know what the receiving service does.

**Status:** source and unit tests added. No APK build or device test performed
in this environment. The MPV endpoint was confirmed using a working curl example:
`POST /api/player/play` with JSON field `source`.

## Using it

1. Build and install the debug APK (below).
2. Open **Share to MPV** from the Android launcher.
3. Enter the complete local endpoint, for example
   `http://html-display:8081/api/player/play` (replace hostname with the LAN IP if needed),
   then tap **Save endpoint**.
4. In YouTube choose Share, then **Share to MPV**.
5. The app sends `POST` with `Content-Type: application/json; charset=utf-8`
   and body `{"source":"https://youtu.be/abc123"}`.
6. HTTP 2xx closes the app; errors remain visible with a retry button.

The phone must reach the endpoint over the LAN. There is no discovery,
account, background service or Android file permission. Cleartext HTTP is
allowed so local NixOS services can be called; communication is unencrypted.
The app does *not* enforce a private-address allowlist: enter only a trusted
local address, and never expose unauthenticated APIs to the Internet.

## Build and test

From this directory on Fedora/Linux, with **Java 17** and **Android SDK 35**
installed (Android Studio can install the SDK). On Fedora, install Java 17
alongside newer Java releases with Fedora's Temurin repository:

```sh
sudo dnf install adoptium-temurin-java-repository
sudo dnf install temurin-17-jdk
```
To select it for just this project's build:

```sh
JAVA_HOME=/usr/lib/jvm/temurin-17-jdk make check
```

Confirm the JDK path with `rpm -ql temurin-17-jdk | grep '/bin/java so a Java 25
installation produces an actionable message instead of Gradle's cryptic
`25.0.5` failure. This does not change your system-wide Java default.

Other available commands:

```sh
make help     # List available commands
make check    # Run unit tests and build the debug APK
make test     # Run unit tests only
make apk      # Build APK only
```

The debug APK is at `app/build/outputs/apk/debug/app-debug.apk`. Install
`make`, `curl`, `unzip`, and `sha256sum` if they are missing. The
Makefile downloads **Gradle 8.9** once, verifies its official SHA-256 checksum,
and caches it under `.gradle-local/`. You **do not need Fedora's system
Gradle package**, which may be a newer, incompatible release.

To generate the standard Gradle Wrapper files, run `make wrapper`. After
that, use `./gradlew :app:testDebugUnitTest` or `./gradlew :app:assembleDebug`
instead of the system `gradle` command. To use Android Studio, open this
`android-url-share` directory; use the Gradle wrapper as the project
distribution once it has been generated.

The build uses Android Gradle Plugin 8.7.3, Kotlin 2.0.21, Java 17,
JUnit 4.13.2, and test-only MockWebServer 4.12.0.

## A code tour for Python developers

| Android/Kotlin term | A useful analogy |
|---|---|
| `MainActivity` | The app window and its event handlers |
| `onCreate` | Callback triggered when the window is created |
| `Intent.ACTION_SEND` | A message delivered from another Android app |
| `Intent.EXTRA_TEXT` | The message payload |
| `AndroidManifest.xml` | OS registration, entrypoints, permissions |
| `SharedPreferences` | Persistent key/value configuration |
| `worker.execute { ... }` | Blocking I/O outside the UI event loop |
| `runOnUiThread { ... }` | Callback to update widgets in the UI thread |
| `object ShareUrl` | A singleton utility module |
| `HttpURLConnection` | Standard-library HTTP, similar to `urllib` |
| `build.gradle.kts` | Build dependencies and application metadata |

**Program flow:** Android reads the manifest's `SEND text/plain` intent filter
and offers this app in its Share menu. On selection, Android creates the
`MainActivity` and gives it the shared text. `ShareUrl.extract` extracts an
HTTP(S) URL without any YouTube-specific logic. The saved endpoint is loaded
from `SharedPreferences`. `HttpPoster.send` performs the POST in a worker
thread, because Android forbids network I/O on its UI thread. On success,
the activity closes; on failure, it shows the error and lets you retry.

Launching the app normally opens the *same* Activity to configure the
destination. The UI is constructed directly in Kotlin rather than in an XML
layout; there are no Compose, Retrofit, dependency injection, databases, or
background services. HTTP 2xx means the receiver accepted the command,
**not** that the video was actually played.

### File map

- `AndroidManifest.xml`: network permission and Share menu registration.
- `MainActivity.kt`: UI, saving settings, share handling and retry.
- `ShareUrl.kt`: pure Kotlin URL extraction/validation.
- `HttpPoster.kt`: plain JVM HTTP POST with JSON encoding.
- `src/test/`: JVM tests for parsing, endpoint validation, JSON escaping,
  actual HTTP method/body and non-2xx responses.

### Testing

The `testDebugUnitTest` task runs JVM unit tests without an Android emulator.
The HTTP tests use the test-only OkHttp MockWebServer library to start an ephemeral
loopback server and inspect the request. No production networking library is added.
For a manual test on a phone: share a YouTube watch URL and a `youtu.be` URL;
verify the controller receives exactly one request; disable Wi-Fi to check
failure reporting; change the endpoint and retry; restart the app to verify
settings persistence.

### Extending to a Browser variant

Reuse the same sources with a second `applicationId` and display label, and
configure the documented browser endpoint:
`http://html-display:8080/api/display/url`.
Both variants can send identical JSON bodies. Android requires *different*
application IDs if the two APKs should be installed simultaneously.
`;
adjust `JAVA_HOME` if necessary. The Makefile checks the Java version before running Gradle, so a Java 25
installation produces an actionable message instead of Gradle's cryptic
`25.0.5` failure. This does not change your system-wide Java default.

Other available commands:

```sh
make help     # List available commands
make check    # Run unit tests and build the debug APK
make test     # Run unit tests only
make apk      # Build APK only
```

The debug APK is at `app/build/outputs/apk/debug/app-debug.apk`. Install
`make`, `curl`, `unzip`, and `sha256sum` if they are missing. The
Makefile downloads **Gradle 8.9** once, verifies its official SHA-256 checksum,
and caches it under `.gradle-local/`. You **do not need Fedora's system
Gradle package**, which may be a newer, incompatible release.

To generate the standard Gradle Wrapper files, run `make wrapper`. After
that, use `./gradlew :app:testDebugUnitTest` or `./gradlew :app:assembleDebug`
instead of the system `gradle` command. To use Android Studio, open this
`android-url-share` directory; use the Gradle wrapper as the project
distribution once it has been generated.

The build uses Android Gradle Plugin 8.7.3, Kotlin 2.0.21, Java 17,
JUnit 4.13.2, and test-only MockWebServer 4.12.0.

## A code tour for Python developers

| Android/Kotlin term | A useful analogy |
|---|---|
| `MainActivity` | The app window and its event handlers |
| `onCreate` | Callback triggered when the window is created |
| `Intent.ACTION_SEND` | A message delivered from another Android app |
| `Intent.EXTRA_TEXT` | The message payload |
| `AndroidManifest.xml` | OS registration, entrypoints, permissions |
| `SharedPreferences` | Persistent key/value configuration |
| `worker.execute { ... }` | Blocking I/O outside the UI event loop |
| `runOnUiThread { ... }` | Callback to update widgets in the UI thread |
| `object ShareUrl` | A singleton utility module |
| `HttpURLConnection` | Standard-library HTTP, similar to `urllib` |
| `build.gradle.kts` | Build dependencies and application metadata |

**Program flow:** Android reads the manifest's `SEND text/plain` intent filter
and offers this app in its Share menu. On selection, Android creates the
`MainActivity` and gives it the shared text. `ShareUrl.extract` extracts an
HTTP(S) URL without any YouTube-specific logic. The saved endpoint is loaded
from `SharedPreferences`. `HttpPoster.send` performs the POST in a worker
thread, because Android forbids network I/O on its UI thread. On success,
the activity closes; on failure, it shows the error and lets you retry.

Launching the app normally opens the *same* Activity to configure the
destination. The UI is constructed directly in Kotlin rather than in an XML
layout; there are no Compose, Retrofit, dependency injection, databases, or
background services. HTTP 2xx means the receiver accepted the command,
**not** that the video was actually played. The first MPV variant sends
`{"source":"..."}`. `HttpPoster.jsonBody(url, field = "url")` allows future
variants to use a different JSON key without duplicating escaping logic.

### File map

- `AndroidManifest.xml`: network permission and Share menu registration.
- `MainActivity.kt`: UI, saving settings, share handling and retry.
- `ShareUrl.kt`: pure Kotlin URL extraction/validation.
- `HttpPoster.kt`: plain JVM HTTP POST with JSON encoding.
- `src/test/`: JVM tests for parsing, endpoint validation, JSON escaping,
  actual HTTP method/body and non-2xx responses.

### Testing

The `testDebugUnitTest` task runs JVM unit tests without an Android emulator.
The HTTP tests use the test-only OkHttp MockWebServer library to start an ephemeral
loopback server and inspect the request. No production networking library is added.
For a manual test on a phone: share a YouTube watch URL and a `youtu.be` URL;
verify the controller receives exactly one request; disable Wi-Fi to check
failure reporting; change the endpoint and retry; restart the app to verify
settings persistence.

### Extending to a Browser variant

Reuse the same sources with a second `applicationId` and display label, and
configure the documented browser endpoint:
`http://html-display:8080/api/display/url`.
Both variants can send identical JSON bodies. Android requires *different*
application IDs if the two APKs should be installed simultaneously.
