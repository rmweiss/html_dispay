# Workspace labels are independent of playback and switching policy.
{ config, lib, ... }:
{
  options.services.htmlDisplayWorkspace.options = lib.mkOption {
    type = lib.types.listOf (lib.types.submodule {
      options = {
        number = lib.mkOption { type = lib.types.ints.positive; };
        label = lib.mkOption { type = lib.types.str; };
      };
    });
    default = [
      { number = 1; label = "Chromium"; }
    ] ++ lib.optional config.services.htmlDisplayVacuumTube.enable {
      number = config.services.htmlDisplayVacuumTube.workspace;
      label = "VacuumTube";
    };
    description = "Numbered Sway workspaces exposed in the Home Assistant workspace selector.";
  };
}
