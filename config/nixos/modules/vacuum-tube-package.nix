# Standalone package override; not imported by the system configuration.
# Pin the Nixpkgs revision that provides the tested upstream release.
{ pkgs ? (builtins.getFlake "github:NixOS/nixpkgs/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6").legacyPackages.${builtins.currentSystem} }:

pkgs.vacuum-tube.overrideAttrs (old: {
  patches = (old.patches or [ ]) ++ [
    ./patches/vacuum-tube-fixed-dial-port.patch
  ];
})
