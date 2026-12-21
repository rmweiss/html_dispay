# Patched package override; usable standalone or from the opt-in service.
# Pin the Nixpkgs revision that provides the tested upstream release.
{ system ? builtins.currentSystem
, pkgs ? (builtins.getFlake "github:NixOS/nixpkgs/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6").legacyPackages.${system}
}:

pkgs.vacuum-tube.overrideAttrs (old: {
  patches = (old.patches or [ ]) ++ [
    ./patches/vacuum-tube-fixed-dial-port.patch
    ./patches/vacuum-tube-background-throttling.patch
  ];
})
