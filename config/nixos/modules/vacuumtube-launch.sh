# Executed by the system service as display. Do not select an arbitrary
# compositor when several sockets exist.
runtime="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export XDG_RUNTIME_DIR="$runtime"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus"
export PULSE_SERVER="unix:$runtime/pulse/native"

rule="assign [app_id=\"^rocks[.]shy[.]VacuumTube$\"] workspace number $VACUUMTUBE_WORKSPACE"
shopt -s nullglob
ready=false
for ((attempt=0; attempt<60; attempt++)); do
    sway_sockets=()
    wayland_sockets=()
    for sock in "$runtime"/sway-ipc.*.sock; do
        if [[ -S "$sock" ]] && swaymsg -s "$sock" -r -t get_version >/dev/null 2>&1; then
            sway_sockets+=("$sock")
        fi
    done
    for sock in "$runtime"/wayland-*; do
        if [[ -S "$sock" ]]; then wayland_sockets+=("$sock"); fi
    done
    if [[ ${#sway_sockets[@]} -eq 1 && ${#wayland_sockets[@]} -eq 1 &&
          -S "$runtime/bus" && -S "$runtime/pulse/native" ]]; then
        export SWAYSOCK="${sway_sockets[0]}"
        export WAYLAND_DISPLAY="${wayland_sockets[0]##*/}"
        if swaymsg -r -t get_config | jq -e --arg rule "$rule" '.config | contains($rule)' >/dev/null &&
           tree=$(swaymsg -r -t get_tree) &&
           jq -e 'any(.. | objects; .app_id? == "chromium" or .window_properties.class? == "Chromium-browser" or .window_properties.class? == "chromium")' <<< "$tree" >/dev/null; then
            if jq -e 'any(.. | objects; .app_id? == "rocks.shy.VacuumTube")' <<< "$tree" >/dev/null; then
                echo "VacuumTube window already exists; stop the manual instance before starting the service." >&2
                exit 1
            fi
            ready=true
            break
        fi
    fi
    sleep 1
done

if [[ "$ready" != true ]]; then
    echo "Waiting for a single Sway/Wayland session, Chromium, audio/session bus and VacuumTube workspace rule. Reload Sway after enabling the module." >&2
    exit 1
fi

install -d -m 0700 -- "$VACUUMTUBE_PROFILE_DIR"
if [[ -n "${VACUUMTUBE_INIT_HELPER:-}" ]]; then
    # Pass our PID, which is unchanged by the exec below. The bounded helper
    # stays in the service cgroup and never manages playback or the main PID.
    "$VACUUMTUBE_INIT_HELPER" "$" &
fi
# Keep MainPID associated with the application, not a polling shell.
exec "$VACUUMTUBE_BINARY" --ozone-platform=wayland \
    --portable="$VACUUMTUBE_PROFILE_DIR" --fullscreen
