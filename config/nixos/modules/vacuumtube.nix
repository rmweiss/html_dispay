# Optional persistent YouTube receiver and independent MQTT controller; no switching policy.
{ config, lib, pkgs, ... }:
let
  cfg = config.services.htmlDisplayVacuumTube;
  launcher = pkgs.writeShellApplication {
    name = "html-display-vacuumtube-launch";
    runtimeInputs = [ pkgs.coreutils pkgs.sway pkgs.jq ];
    text = builtins.readFile ./vacuumtube-launch.sh;
  };
  initializer = pkgs.writeShellApplication {
    name = "html-display-vacuumtube-initialize";
    runtimeInputs = [ pkgs.coreutils pkgs.sway pkgs.jq pkgs.curl ];
    text = builtins.readFile ./vacuumtube-initialize.sh;
  };
  mqttPython = pkgs.python3.withPackages (ps: [ ps.dbus-python ps.paho-mqtt ]);
  firewallPorts = {
    allowedTCPPorts = [ cfg.dialPort ];
    allowedUDPPorts = [ 1900 ];
  };
in {
  options.services.htmlDisplayVacuumTube = {
    enable = lib.mkEnableOption "persistent VacuumTube YouTube receiver";
    package = lib.mkOption {
      type = lib.types.package;
      default = import ./vacuum-tube-package.nix { system = pkgs.stdenv.hostPlatform.system; };
      description = "VacuumTube package with the fixed DIAL port and screensaver state patches.";
    };
    profileDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/display/vacuumtube-test";
      description = "Persistent private portable profile; defaults to the tested profile to preserve sign-in and settings.";
    };
    workspace = lib.mkOption {
      type = lib.types.ints.between 2 99;
      default = 2;
      description = "Dedicated Sway workspace number; workspace 1 is reserved for Chromium.";
    };
    dialPort = lib.mkOption {
      type = lib.types.ints.between 1024 65535;
      default = 18100;
      description = "Fixed unprivileged DIAL HTTP port.";
    };
    initializeVisible = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Allow one brief startup-only workspace switch if the hidden YouTube DIAL endpoint stays at 404, restoring focus after readiness or timeout. Disable to keep focus entirely manual.";
    };
    mqtt = {
      enable = lib.mkEnableOption "independent VacuumTube MPRIS/MQTT controller";
      broker = lib.mkOption {
        type = lib.types.str;
        default = "tcp://192.168.10.12:1883";
        description = "Trusted MQTT broker (TCP without authentication).";
      };
      prefix = lib.mkOption {
        type = lib.types.str;
        default = "html-display/vacuumtube";
        description = "Separate MQTT topic prefix for VacuumTube; must not conflict with MPV.";
      };
    };
    openFirewall = lib.mkEnableOption "DIAL discovery and HTTP firewall exceptions on a trusted network";
    firewallInterface = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "enp1s0";
      description = "Restrict DIAL firewall exceptions to this interface; null uses global rules. Only relevant when openFirewall is enabled.";
    };
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [
    {
      assertions = [
        {
          assertion = lib.hasPrefix "/home/display/" cfg.profileDir;
          message = "VacuumTube profileDir must be an absolute private path below /home/display (not in Git or the Nix store).";
        }
        {
          assertion = cfg.firewallInterface == null || cfg.firewallInterface != "";
          message = "VacuumTube firewallInterface must be null or a nonempty interface name.";
        }
      ];

      systemd.services.html-display-vacuumtube = {
        description = "Persistent HTML Display VacuumTube receiver";
        wantedBy = [ "html-display-sway.service" ];
        # network.target only means NetworkManager has started; the first
        # YouTube request failed during a Wi-Fi boot before connectivity.
        wants = [ "network-online.target" ];
        after = [ "html-display-sway.service" "network-online.target" ];
        bindsTo = [ "html-display-sway.service" ];
        partOf = [ "html-display-sway.service" ];
        # Wait for the graphical session in the launcher, including when
        # Sway was intentionally not restarted by nixos-rebuild switch.
        environment = {
          XDG_SESSION_TYPE = "wayland";
          XDG_CURRENT_DESKTOP = "sway";
          XDG_SESSION_DESKTOP = "sway";
          LIBVA_DRIVER_NAME = "iHD";
          PULSE_PROP = "media.role=Takeover";
          PULSE_SINK = "html-display-takeover";
          VACUUMTUBE_BINARY = "${cfg.package}/bin/VacuumTube";
          VACUUMTUBE_PROFILE_DIR = cfg.profileDir;
          VACUUMTUBE_SCREENSAVER_STATE = "/run/html-display-vacuumtube/screensaver";
          VACUUMTUBE_WORKSPACE = toString cfg.workspace;
          VACUUMTUBE_DIAL_PORT = toString cfg.dialPort;
        };
        serviceConfig = {
          Type = "simple";
          User = "display";
          Group = "users";
          WorkingDirectory = "/home/display";
          UMask = "0077";
          RuntimeDirectory = "html-display-vacuumtube";
          RuntimeDirectoryMode = "0700";
          ExecStart = "${launcher}/bin/html-display-vacuumtube-launch";
          # Run the workaround as a tracked systemd post-start command, not
          # an untracked child of the exec'ing Electron launcher.
          ExecStartPost = lib.optionals cfg.initializeVisible [
            "${pkgs.coreutils}/bin/sleep 3"
            "-${initializer}/bin/html-display-vacuumtube-initialize $MAINPID"
          ];
          TimeoutStartSec = "180s";
          Restart = "always";
          RestartSec = "5s";
          KillMode = "control-group";
          TimeoutStopSec = "15s";
        };
        unitConfig.StartLimitIntervalSec = 0;
      };
    }
    (lib.mkIf cfg.mqtt.enable {
      assertions = [
        {
          assertion = lib.hasPrefix "tcp://" cfg.mqtt.broker;
          message = "VacuumTube MQTT broker must use tcp://host[:port].";
        }
        {
          assertion = cfg.mqtt.prefix != (config.services.htmlDisplayMPV.mqttPrefix or "html-display/mpv");
          message = "VacuumTube MQTT prefix must differ from MPV.";
        }
      ];
      systemd.services.html-display-vacuumtube-controller = {
        description = "Independent HTML Display VacuumTube MPRIS MQTT controller";
        wantedBy = [ "multi-user.target" ];
        wants = [ "network-online.target" ];
        after = [ "network-online.target" ];
        # Deliberately not PartOf/Requires the receiver or Sway: report
        # receiver/MPRIS unavailability and rediscover after their restart.
        environment = {
          VACUUMTUBE_MQTT_BROKER = cfg.mqtt.broker;
          VACUUMTUBE_MQTT_PREFIX = cfg.mqtt.prefix;
          VACUUMTUBE_SCREENSAVER_STATE = "/run/html-display-vacuumtube/screensaver";
          VACUUMTUBE_DIAL_PORT = toString cfg.dialPort;
          PYTHONDONTWRITEBYTECODE = "1";
        };
        serviceConfig = {
          Type = "simple";
          User = "display";
          Group = "users";
          UMask = "0077";
          ExecStart = "${mqttPython}/bin/python3 ${./vacuumtube-mqtt/controller.py}";
          Restart = "always";
          RestartSec = "3s";
          KillMode = "control-group";
          TimeoutStopSec = "15s";
        };
      };
    })
    (lib.mkIf (cfg.openFirewall && cfg.firewallInterface == null) {
      networking.firewall = firewallPorts;
    })
    (lib.mkIf (cfg.openFirewall && cfg.firewallInterface != null) {
      networking.firewall.interfaces = lib.optionalAttrs (cfg.firewallInterface != null) {
        ${cfg.firewallInterface} = firewallPorts;
      };
    })
  ]);
}
