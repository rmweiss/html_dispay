{ pkgs, lib, ... }:

{
  # The player advertises its HTTP/WebSocket listener over mDNS.
  # The appliance is intended for a trusted LAN, like its other services.
  networking.firewall.allowedTCPPorts = [ 8927 ];
  networking.firewall.allowedUDPPorts = [ 5353 ];

  systemd.user.services.sendspin = {
    description = "Independent Sendspin music player";
    wantedBy = [ "default.target" ];

    # Reuse the lingering display user's audio session; no Sway dependency.
    unitConfig.ConditionUser = "display";
    wants = [ "pipewire-pulse.socket" "wireplumber.service" ];
    after = [ "pipewire-pulse.socket" "wireplumber.service" ];

    serviceConfig = {
      Type = "simple";
      Environment = [
        # miniaudio loads these libraries dynamically; without them the tested
        # Nixpkgs 1.7.0 binary enumerated only NULL Playback Device.
        "LD_LIBRARY_PATH=${lib.makeLibraryPath [ pkgs.libpulseaudio pkgs.alsa-lib ]}"
        "PULSE_PROP=media.role=External"
        # Retain the client_id written by the manual test (or generated on
        # first start). Keep this writable and outside the Nix store.
        "XDG_CONFIG_HOME=%h/.config"
      ];
      ExecStart = ''${pkgs.sendspin-go}/bin/sendspin-go -daemon -name html-display -port 8927 -audio-device "HTML Display External" -config %h/.config/sendspin/player.yaml'';
      Restart = "always";
      RestartSec = "5s";
    };
  };
}
