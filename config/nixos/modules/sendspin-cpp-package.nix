{ lib
, stdenv
, fetchurl
, autoPatchelfHook
, avahi-compat
, alsa-lib
, portaudio
, libpulseaudio
, pipewire
}:

stdenv.mkDerivation (finalAttrs: {
  pname = "sendspin-cpp-cli";
  version = "1.0.1";

  # Pin the exact upstream x86-64 release tested on the N100. This is a
  # binary package, not a source build or an invocation of the installer.
  src = fetchurl {
    url = "https://github.com/Sendspin/sendspin-cpp-cli/releases/download/v${finalAttrs.version}/sendspin-cli-${finalAttrs.version}-linux-x86_64.tar.gz";
    hash = "sha256-tLiwZ4mXkpX7wk6Fj1xUaVniS7YZ2rFn2zchONDR6L0=";
  };

  nativeBuildInputs = [ autoPatchelfHook ];
  buildInputs = [
    avahi-compat # libdns_sd.so.1, required even in direct server mode
    alsa-lib
    portaudio
    libpulseaudio
    pipewire
    stdenv.cc.cc.lib
  ];

  dontBuild = true;
  dontStrip = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 usr/local/bin/sendspin-cli "$out/bin/sendspin-cli"
    runHook postInstall
  '';

  # Run after autoPatchelfHook, without audio hardware or a server.
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    "$out/bin/sendspin-cli" --version | grep -F "${finalAttrs.version}"
    runHook postInstallCheck
  '';

  meta = {
    description = "Sendspin reference CLI player (upstream binary release)";
    homepage = "https://github.com/Sendspin/sendspin-cpp-cli";
    license = lib.licenses.asl20;
    platforms = [ "x86_64-linux" ];
    mainProgram = "sendspin-cli";
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
})
