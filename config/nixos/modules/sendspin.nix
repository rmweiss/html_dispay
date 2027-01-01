{ pkgs, ... }:

let
  sendspinCli = pkgs.callPackage ./sendspin-cpp-package.nix { };
in
{
  # Expose the same packaged executable for status and device diagnostics.
  environment.systemPackages = [ sendspinCli ];

  systemd.user.services.sendspin = {
    description = "Independent Sendspin reference music player";
    wantedBy = [ "default.target" ];

    # Reuse the lingering display user's audio session; no Sway dependency.
    unitConfig.ConditionUser = "display";
    wants = [ "pipewire.socket" "wireplumber.service" ];
    after = [ "pipewire.socket" "wireplumber.service" ];

    # NixOS quotes the environment value when generating the user unit.
    # Native PipeWire stream properties, not PulseAudio stream rules.
    environment.PIPEWIRE_PROPS = "{ media.role=External }";

    serviceConfig = {
      Type = "simple";
      # Keep client identity and encrypted pairing outside the Nix store.
      # %S is the user manager's state root (normally ~/.local/state).
      StateDirectory = "sendspin-cli";
      StateDirectoryMode = "0700";

      # Tested outgoing connection; no inbound listener or mDNS required.
      # Allow playback without PIN pairing; retain the configured server and state.
      # Keep software volume control and default latency/buffering.
      ExecStart = "${sendspinCli}/bin/sendspin-cli -n html-display -s 192.168.10.12:8927 -o pipewire:html-display-external --state-dir %S/sendspin-cli --allow-unpaired";
      Restart = "always";
      RestartSec = "5s";
    };
  };
}
