# Administrative swaymsg shortcut for the display session (also from SSH).
display_uid=$(id -u display)
if [[ "$(id -u)" != "$display_uid" ]]; then
    # Use the NixOS setuid wrapper, not sudo directly from the Nix store.
    exec /run/wrappers/bin/sudo -u display -H -- "$0" "$@"
fi

export XDG_RUNTIME_DIR="/run/user/$display_uid"
shopt -s nullglob
sockets=()
for sock in "$XDG_RUNTIME_DIR"/sway-ipc.*.sock; do
    if [[ -S "$sock" ]] && timeout 2s swaymsg -s "$sock" -r -t get_version >/dev/null 2>&1; then
        sockets+=("$sock")
    fi
done

if [[ ${#sockets[@]} -ne 1 ]]; then
    printf 'sw: expected one live Sway socket in %s, found %s\n' "$XDG_RUNTIME_DIR" "${#sockets[@]}" >&2
    exit 1
fi

export SWAYSOCK="${sockets[0]}"
exec swaymsg -s "$SWAYSOCK" "$@"
