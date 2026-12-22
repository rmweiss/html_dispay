# /etc/nixos/configuration.nix
{ config, pkgs, lib, utils, ... }:

{
  imports = [
    /etc/nixos/hardware-configuration.nix
    ./modules/tv.nix
    ./modules/mpv.nix
    ./modules/vacuumtube.nix
    ./modules/workspace.nix
  ];

  # Boot loader
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  boot.loader.timeout = 0;

  boot.tmp.useTmpfs = true;

  # ---------------------------------------------------------------------------
  # Basic system
  # ---------------------------------------------------------------------------

  # IMPORTANT: tty1 is reserved for the Sway kiosk, not a login prompt.
  # During nixos-rebuild switch, NixOS was starting getty@tty1. Because
  # html-display-sway conflicts with getty@tty1, this stopped Sway and also
  # stopped html-display-server (which has PartOf/Requires dependencies).
  # The observed result was a text console and both kiosk units inactive.
  # Do not re-enable either tty1 getty unit without redesigning tty ownership.
  systemd.services."getty@tty1".enable = false;
  systemd.services."autovt@tty1".enable = false;

  # Sway keeps tty1 during rebuilds; server upgrades may restart the controller.
  # We deliberately prefer predictable deployment to uninterrupted server uptime.
  # This does NOT disable systemd's serviceConfig.Restart = "always" for crashes.
  systemd.services.html-display-sway.restartIfChanged = false;
  systemd.services.html-display-server.restartIfChanged = true;

  networking.hostName = "html-display";
  networking.networkmanager.enable = true;
  networking.firewall.allowedTCPPorts = [ 8080 8081 ];

  time.timeZone = "Europe/Zurich";

  # Useful for remote administration.
  services.openssh = {
    enable = true;
    openFirewall = true;
    settings = {
      PasswordAuthentication = true;
      PermitRootLogin = "yes";
    };
  };


  hardware.graphics = {
    enable = true;
    extraPackages = with pkgs; [
      intel-media-driver
    ];
  };

  environment.sessionVariables = {
    LIBVA_DRIVER_NAME = "iHD";
  };

  services.logind.settings.Login = {
    HandlePowerKey = "suspend";
  };

  # ---------------------------------------------------------------------------
  # Display user
  # ---------------------------------------------------------------------------

  users.users.display = {
    isNormalUser = true;
    description = "HTML Display";
    # Run audio services at boot and retain hardware access without a kiosk session.
    linger = true;
    extraGroups = [ "audio" ];
  };

  # ---------------------------------------------------------------------------
  # Admin user
  # ---------------------------------------------------------------------------


  users.users.admin = {
    isNormalUser = true;
    extraGroups = [ "wheel" "video" "dialout"];
  };


  # ---------------------------------------------------------------------------
  # Chromium kiosk
  # ---------------------------------------------------------------------------

  systemd.tmpfiles.rules = [
    "d /run/html-display 0755 display users -"
    "d /run/html-display/chromium 0700 display users -"
  ];

  programs.sway = {
    enable = true;
    wrapperFeatures.gtk = false;
  };

  # Local page is available even before the Go HTTP server is listening.
  environment.etc."html-display/startup.html".text = ''
    <!doctype html>
    <html><head><meta charset="utf-8"><style>
      html, body { margin: 0; width: 100%; height: 100%; background: #000; }
    </style></head><body></body></html>
  '';

  environment.etc."html-display/sway.conf".text = ''
    # No normal desktop chrome.
    default_border none
    default_floating_border none

    # Hide the mouse pointer after 2 seconds of inactivity.
    seat * hide_cursor 2000

    # Use 4K at 60 Hz for smooth playback of 60 fps video.
    # Validated as an advertised mode on the Samsung HDMI-A-3 display.
    output HDMI-A-3 mode 3840x2160@60Hz

    # Black background.
    output * bg #000000 solid_color

    # Gamma controller is independent of Chromium and the HTTP server.
    # The Sway-launched process has the correct Wayland environment.
    exec ${pkgs.wl-gammarelay-rs}/bin/wl-gammarelay-rs

    # Start Chromium.
    exec ${pkgs.chromium}/bin/chromium \
      --user-data-dir=/run/html-display/chromium \
      --ozone-platform=x11 \
      --kiosk \
      --no-first-run \
      --disable-session-crashed-bubble \
      --autoplay-policy=no-user-gesture-required \
      --remote-debugging-port=9222 \
      file:///etc/html-display/startup.html

    # Chromium should occupy the entire output even if Chromium itself
    # doesn't request fullscreen correctly.
    for_window [app_id="chromium"] fullscreen enable
    for_window [class="Chromium-browser"] fullscreen enable
    for_window [class="chromium"] fullscreen enable

    ${lib.optionalString config.services.htmlDisplayVacuumTube.enable ''
      # VacuumTube stays on its dedicated workspace; HA/manual controls switch focus.
      assign [app_id="^rocks[.]shy[.]VacuumTube$"] workspace number ${toString config.services.htmlDisplayVacuumTube.workspace}
      no_focus [app_id="^rocks[.]shy[.]VacuumTube$"]
      for_window [app_id="^rocks[.]shy[.]VacuumTube$"] fullscreen enable
    ''}
  '';

  systemd.services.html-display-sway = {
    description = "HTML Display Sway session";

    wantedBy = [ "graphical.target" ];
    after = [
      "systemd-user-sessions.service"
      "systemd-logind.service"
    ];

    conflicts = [ "getty@tty1.service" ];

    serviceConfig = {
      User = "display";

      PAMName = "login";

      TTYPath = "/dev/tty1";
      StandardInput = "tty";
      StandardOutput = "journal";
      StandardError = "journal";

      Environment = [
        "XDG_SESSION_TYPE=wayland"
        "XDG_CURRENT_DESKTOP=sway"
        "XDG_SESSION_DESKTOP=sway"
        "LIBVA_DRIVER_NAME=iHD"
      ];

      ExecStart = "${pkgs.sway}/bin/sway --config /etc/html-display/sway.conf";

      Restart = "always";
      RestartSec = "2s";
    };

    unitConfig = {
      StartLimitIntervalSec = 30;
      StartLimitBurst = 10;
    };
  };

  # ---------------------------------------------------------------------------
  # HTML display control server, built from the checked-out Git source
  # ---------------------------------------------------------------------------

  services.htmlDisplayTV = {
    enable = true;
    lifecycle.enable = true;
    osdOnStartup = "off";
  };

  # Independent MPV controller and minimal LAN web interface.
  services.htmlDisplayMPV = {
    enable = true;
    httpListen = "0.0.0.0:8081";
    # Private, manually maintained yt-dlp cookie export. Do not put its
    # contents in Nix/Git; only the path is stored in this configuration.
    youtubeCookiesFile = "/home/display/youtube-cookies.txt";
  };

  # Opt-in persistent receiver. When enabling, reload Sway once so the
  # workspace assignment is active before the service launches.
  services.htmlDisplayVacuumTube = {
    enable = false;
    # openFirewall = true; # only on a trusted network
    # firewallInterface = "enp1s0"; # set to the appliance's LAN interface
  };

  systemd.services.html-display-server = {

    description = "HTML Display Control Server";

    wantedBy = [ "multi-user.target" ];

    # Chromium is provided by the sway service.
    after = [
      "network.target"
      "html-display-sway.service"
    ];

    requires = [
      "html-display-sway.service"
    ];

    partOf = [
      "html-display-sway.service"
    ];
  
    serviceConfig = {
      Type = "simple";
      User = "display";
      Group = "users";

      ExecStart = "${pkgs.callPackage ./modules/html-display-server.nix { }}/bin/html-display-server -mqtt-broker tcp://192.168.10.12:1883 -brightness-backend ${pkgs.systemd}/bin/busctl -volume-backend ${pkgs.wireplumber}/bin/wpctl -workspace-backend ${pkgs.sway}/bin/swaymsg -workspace-options ${utils.escapeSystemdExecArg (builtins.toJSON config.services.htmlDisplayWorkspace.options)}";

      StateDirectory = "html-display";

      Restart = "always";
      RestartSec = "2s";
    };
  };


  # ---------------------------------------------------------------------------
  # Audio
  # ---------------------------------------------------------------------------

  security.rtkit.enable = true;

  # The N100's built-in Intel adapter is already detected and unblocked.
  # BlueZ stores paired/trusted devices in /var/lib/bluetooth across reboots.
  # Pair new devices using bluetoothctl; no pairing UI or MQTT service needed.
  hardware.bluetooth = {
    enable = true;
    settings.General.Name = "HTML Display";
  };


  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;

    wireplumber = {
      enable = true;

      extraConfig."10-html-display" = {

        "wireplumber.settings" = {
          # Don't remember a manually selected profile/route from
          # whatever monitor happened to be connected previously.
          "device.restore-profile" = false;
          "device.restore-routes" = false;
        };

        # Incoming phone audio is a native BlueZ PipeWire playback stream,
        # not a pipewire-pulse stream. Match the observed bluez_input.* node
        # regardless of the paired device's Bluetooth address.
        "monitor.bluez.rules" = [
          {
            matches = [
              {
                "node.name" = "~bluez_input.*";
              }
            ];
            actions.update-props = {
              "media.role" = "Bluetooth";
              "target.object" = "html-display-bluetooth";
            };
          }
        ];

        "monitor.alsa.rules" = [
          {
            # Set the default HDMI master volume to 75%. WirePlumber's
            # route-volume setting uses a cubic scale (0.75 ^ 3).
            matches = [
              {
                "device.name" = "alsa_card.pci-0000_00_1f.3";
              }
            ];
            actions.update-props = {
              "device.routes.default-sink-volume" = 0.421875;
            };
          }
          {
            matches = [
              {
                "node.name" = "~alsa_output.*hdmi.*";
              }
            ];

            actions = {
              update-props = {
                # Prefer an available HDMI/DP sink over analog audio.
                "priority.session" = 2000;
              };
            };
          }
        ];


        "device.profile.priority.rules" = [
          {
            matches = [
              {
                "device.name" = "alsa_card.pci-0000_00_1f.3";
              }
            ];
            actions = {
              update-props = {
                priorities = [ "output:hdmi-stereo" ];
              };
            };
          }
        ];

      };
    };
  };

  # Raw SPA-JSON preserves unquoted component dependency names. WirePlumber
  # 0.5.14 rejected the quoted requires array generated by extraConfig.
  services.pipewire.wireplumber.configPackages = [
    (pkgs.writeTextDir
      "share/wireplumber/wireplumber.conf.d/90-audio-priority.conf"
      ''
        wireplumber.profiles = {
          main = {
            policy.linking.role-based = required
            html-display.role.external = required
            html-display.role.browser = required
            html-display.role.bluetooth = required
            html-display.role.takeover = required
          }
        }
        wireplumber.settings = {
          linking.role-based.duck-level = 0.0
        }
        wireplumber.components = [
          {
            name = libpipewire-module-loopback
            type = pw-module
            provides = html-display.role.external
            requires = [ support.export-core, pw.node-factory.adapter ]
            arguments = {
              node.description = "HTML Display External"
              capture.props = {
                node.name = "html-display-external"
                media.class = Audio/Sink
                audio.position = [ FL, FR ]
                device.intended-roles = [ "External" ]
                policy.role-based.target = true
                policy.role-based.priority = 10
                policy.role-based.action.same-priority = "mix"
                policy.role-based.action.lower-priority = "duck"
              }
              playback.props = {
                node.name = "html-display-external-output"
                audio.position = [ FL, FR ]
                node.passive = true
                media.role = "Loopback"
                target.object = "alsa_output.pci-0000_00_1f.3.hdmi-stereo"
              }
            }
          }
          {
            name = libpipewire-module-loopback
            type = pw-module
            provides = html-display.role.browser
            requires = [ support.export-core, pw.node-factory.adapter ]
            arguments = {
              node.description = "HTML Display Browser"
              capture.props = {
                node.name = "html-display-browser"
                media.class = Audio/Sink
                audio.position = [ FL, FR ]
                device.intended-roles = [ "Browser" ]
                policy.role-based.target = true
                policy.role-based.priority = 20
                policy.role-based.action.same-priority = "mix"
                policy.role-based.action.lower-priority = "duck"
              }
              playback.props = {
                node.name = "html-display-browser-output"
                audio.position = [ FL, FR ]
                node.passive = true
                media.role = "Loopback"
                target.object = "alsa_output.pci-0000_00_1f.3.hdmi-stereo"
              }
            }
          }
          {
            # Conscious, phone-initiated audio takes precedence over the browser
            # and background player, but remains below explicit MPV takeover.
            name = libpipewire-module-loopback
            type = pw-module
            provides = html-display.role.bluetooth
            requires = [ support.export-core, pw.node-factory.adapter ]
            arguments = {
              node.description = "HTML Display Bluetooth"
              capture.props = {
                node.name = "html-display-bluetooth"
                media.class = Audio/Sink
                audio.position = [ FL, FR ]
                device.intended-roles = [ "Bluetooth" ]
                policy.role-based.target = true
                policy.role-based.priority = 30
                policy.role-based.action.same-priority = "mix"
                policy.role-based.action.lower-priority = "duck"
              }
              playback.props = {
                node.name = "html-display-bluetooth-output"
                audio.position = [ FL, FR ]
                node.passive = true
                media.role = "Loopback"
                target.object = "alsa_output.pci-0000_00_1f.3.hdmi-stereo"
              }
            }
          }
          {
            # Highest-priority audio for fullscreen mpv video takeover.
            name = libpipewire-module-loopback
            type = pw-module
            provides = html-display.role.takeover
            requires = [ support.export-core, pw.node-factory.adapter ]
            arguments = {
              node.description = "HTML Display Takeover"
              capture.props = {
                node.name = "html-display-takeover"
                media.class = Audio/Sink
                audio.position = [ FL, FR ]
                device.intended-roles = [ "Takeover" ]
                policy.role-based.target = true
                policy.role-based.priority = 40
                policy.role-based.action.same-priority = "mix"
                policy.role-based.action.lower-priority = "duck"
              }
              playback.props = {
                node.name = "html-display-takeover-output"
                audio.position = [ FL, FR ]
                node.passive = true
                media.role = "Loopback"
                target.object = "alsa_output.pci-0000_00_1f.3.hdmi-stereo"
              }
            }
          }
        ]
      '')
  ];

  services.pipewire.extraConfig.pipewire-pulse."90-audio-priority" = {
    "stream.rules" = [
      {
        matches = [
          {
            "application.process.binary" = "squeezelite-pulse";
            "media.class" = "Stream/Output/Audio";
          }
        ];
        actions.update-props = {
          "media.role" = "External";
          "target.object" = "html-display-external";
        };
      }
      {
        matches = [
          {
            "application.process.binary" = "chromium";
            "media.class" = "Stream/Output/Audio";
          }
        ];
        actions.update-props = {
          "media.role" = "Browser";
          "target.object" = "html-display-browser";
        };
      }
    ];
  };

  # ---------------------------------------------------------------------------
  # Squeezelite
  # ---------------------------------------------------------------------------

  systemd.user.services.squeezelite = {
    description = "Independent Squeezelite player";
    wantedBy = [ "default.target" ];

    # NixOS installs user units for all users; run this one only as display.
    unitConfig.ConditionUser = "display";
    wants = [ "pipewire-pulse.socket" "wireplumber.service" ];
    after = [ "pipewire-pulse.socket" "wireplumber.service" ];
    serviceConfig = {
      # Machine-specific Music Assistant address and Slimproto port.
      ExecStart = "${pkgs.squeezelite-pulse}/bin/squeezelite-pulse -n html-display -s 192.168.10.12:3483";
      Restart = "always";
      RestartSec = "5s";
    };
  };

  # ---------------------------------------------------------------------------
  # Useful tools for administration/debugging
  # ---------------------------------------------------------------------------

  environment.systemPackages = with pkgs; [
    # Keep audio ownership stable without pinning video/stream options.
    # Invoke in display's Wayland/PulseAudio session; pass MPV flags as normal.
    (pkgs.writeShellScriptBin "html-display-mpv" ''
      export PULSE_PROP="media.role=Takeover"
      exec ${pkgs.mpv}/bin/mpv \
        --ao=pulse \
        --audio-device=pulse/html-display-takeover \
        "$@"
    '')
    (pkgs.writeShellApplication {
      name = "sw";
      runtimeInputs = [ pkgs.coreutils pkgs.sway ];
      text = builtins.readFile ./modules/sw.sh;
    })
    chromium
    mpv
    yt-dlp
    deno
    socat
    curl
    git
    htop
    vim
    libcec
    v4l-utils
    usbutils
  ];


  # ---------------------------------------------------------------------------
  # Nix
  # ---------------------------------------------------------------------------

  nix.settings.experimental-features = [
    "nix-command"
    "flakes"
  ];


  # Set this to the NixOS release originally used to install the machine.
  # Don't change it during normal upgrades.
  system.stateVersion = "26.05";
}
