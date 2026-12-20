# Android URL share forwarder development commands.
#
# Use from this directory:
#   make check     # test + build debug APK
#   make apk       # build debug APK
#   make test      # run local JVM unit tests
#
# Fedora's system-wide Gradle may be too new for this project. This file
# downloads the pinned, checksum-verified Gradle 8.9 distribution once and
# caches it under .gradle-local/ (ignored by Git). Android SDK + Java 17
# are still required for Android builds.

JAVA := $(if $(JAVA_HOME),$(JAVA_HOME)/bin/java,java)
GRADLE_VERSION := 8.9
GRADLE_SHA256 := d725d707bfabd4dfdc958c624003b3c80accc03f7037b5122c4b1d0ef15cecab
GRADLE_DIR := .gradle-local/gradle-$(GRADLE_VERSION)
GRADLE := $(GRADLE_DIR)/bin/gradle
APK := app/build/outputs/apk/debug/app-debug.apk

.PHONY: help test apk check clean wrapper gradle-version check-java

help:
	@printf '%s\n' \
	  'Android URL Share Forwarder' \
	  '' \
	  '  make check          Run unit tests and build the debug APK' \
	  '  make test           Run JVM unit tests' \
	  '  make apk            Build the debug APK' \
	  '  make clean          Remove Gradle build outputs' \
	  '  make gradle-version Show pinned Gradle version' \
	  '  make wrapper        Generate standard Gradle wrapper files for Android Studio' \
	  '' \
	  'Prerequisites: Java 17, Android SDK 35, curl, unzip, sha256sum.' \
	  'Run from android-url-share/.'

# Gradle 8.9 cannot start under Java 25. Check the JVM that Gradle will use.
# The Android Gradle Plugin 8.7.3 build is tested with JDK 17.
check-java:
	@version_line=$$("$(JAVA)" -version 2>&1 | head -n 1); \
	major=$$(printf '%s\n' "$$version_line" | sed -nE 's/.*version "?([0-9]+).*/\1/p'); \
	if [ "$$major" != "17" ]; then \
	  echo "Android build requires Java 17; detected: $$version_line" >&2; \
	  echo "Fedora: sudo dnf install adoptium-temurin-java-repository temurin-17-jdk" >&2; \
	  echo "Then: JAVA_HOME=<path-to-temurin-17-JDK> make check" >&2; \
	  exit 1; \
	fi

$(GRADLE):
	@command -v curl >/dev/null || { echo "Missing curl" >&2; exit 1; }
	@command -v unzip >/dev/null || { echo "Missing unzip" >&2; exit 1; }
	@command -v sha256sum >/dev/null || { echo "Missing sha256sum" >&2; exit 1; }
	@mkdir -p .gradle-local
	@echo "Downloading pinned Gradle $(GRADLE_VERSION) (first run only)..."
	@curl --fail --location --retry 3 --output .gradle-local/gradle-$(GRADLE_VERSION)-bin.zip \
	  https://services.gradle.org/distributions/gradle-$(GRADLE_VERSION)-bin.zip
	@echo "$(GRADLE_SHA256)  .gradle-local/gradle-$(GRADLE_VERSION)-bin.zip" | sha256sum --check --status || { \
	  echo "Gradle download failed checksum verification" >&2; \
	  rm -f .gradle-local/gradle-$(GRADLE_VERSION)-bin.zip; \
	  exit 1; \
	}
	@unzip -q .gradle-local/gradle-$(GRADLE_VERSION)-bin.zip -d .gradle-local
	@rm -f .gradle-local/gradle-$(GRADLE_VERSION)-bin.zip

test: check-java $(GRADLE)
	$(GRADLE) :app:testDebugUnitTest

apk: check-java $(GRADLE)
	$(GRADLE) :app:assembleDebug
	@echo "APK: $(APK)"

check: check-java $(GRADLE)
	$(GRADLE) :app:testDebugUnitTest :app:assembleDebug
	@echo "APK: $(APK)"

clean: check-java $(GRADLE)
	$(GRADLE) clean

gradle-version: check-java $(GRADLE)
	$(GRADLE) --version

# Optional: creates gradlew, gradlew.bat and gradle/wrapper/ files.
# Once generated, run ./gradlew rather than system Gradle.
wrapper: check-java $(GRADLE)
	$(GRADLE) wrapper --gradle-version $(GRADLE_VERSION) --distribution-type bin \
	  --gradle-distribution-sha256-sum $(GRADLE_SHA256)
