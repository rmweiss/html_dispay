# One-shot readiness workaround. Run alongside the service's main process
# with its validated Sway socket. This is not a playback switching policy.
pid="$1"
target="$VACUUMTUBE_WORKSPACE"
url="http://127.0.0.1:$VACUUMTUBE_DIAL_PORT/apps/YouTube"
previous=""
switched=false

focused_workspace() {
    swaymsg -r -t get_workspaces | jq -er '.[] | select(.focused == true) | .num'
}
switch_workspace() {
    swaymsg -r "workspace --no-auto-back-and-forth number $1" |
        jq -e 'length > 0 and all(.[]; .success == true)' >/dev/null
}
ready_code() {
    # Never log the DIAL body (it can contain session identifiers).
    curl --noproxy '*' --connect-timeout 1 --max-time 2 -s -o /dev/null -w '%{http_code}' "$url" || true
}
restore_workspace() {
    [[ "$switched" == true ]] || return 0
    local current
    current=$(focused_workspace 2>/dev/null) || return 0
    if [[ "$current" == "$target" ]]; then
        if switch_workspace "$previous"; then
            echo "VacuumTube initialization: restored workspace $previous"
        else
            echo "VacuumTube initialization: could not restore workspace $previous" >&2
        fi
    else
        echo "VacuumTube initialization: focus changed, leaving it unchanged"
    fi
}
trap restore_workspace EXIT
trap 'exit 0' TERM INT HUP

# Leave manual/HA focus changes alone, including unnamed/unnumbered workspaces.
initial=$(focused_workspace 2>/dev/null) || exit 0
if [[ ! "$initial" =~ ^[1-9][0-9]*$ ]]; then
    echo "VacuumTube initialization: not on a numbered workspace; skipping focus workaround"
    exit 0
fi

# Wait for our own window on the assigned workspace and a DIAL response.
# Five successive 404s avoid switching during normal page initialization.
hidden_404s=0
needs_visibility=false
for ((attempt=0; attempt<30; attempt++)); do
    kill -0 "$pid" 2>/dev/null || exit 0
    current=$(focused_workspace 2>/dev/null) || exit 0
    if [[ "$current" != "$initial" ]]; then
        echo "VacuumTube initialization: workspace changed during startup, not switching"
        exit 0
    fi
    workspaces=$(swaymsg -r -t get_workspaces) || exit 0
    if name=$(jq -er --argjson target "$target" '.[] | select(.num == $target) | .name' <<< "$workspaces") &&
       tree=$(swaymsg -r -t get_tree) &&
       jq -e --arg name "$name" --argjson pid "$pid" '
         any(.. | objects | select(.type? == "workspace" and .name? == $name);
             any(.. | objects; .app_id? == "rocks.shy.VacuumTube" and .pid? == $pid))
       ' <<< "$tree" >/dev/null; then
        code=$(ready_code)
        if [[ "$code" == 200 ]]; then
            echo "VacuumTube initialization: DIAL ready without switching"
            exit 0
        elif [[ "$code" == 404 && "$current" != "$target" ]]; then
            hidden_404s=$((hidden_404s + 1))
            if ((hidden_404s >= 5)); then
                needs_visibility=true
                break
            fi
        else
            hidden_404s=0
        fi
    fi
    sleep 1
done

if [[ "$needs_visibility" != true ]]; then
    echo "VacuumTube initialization: DIAL not ready; no workspace switch attempted" >&2
    exit 0
fi

# Recheck focus and liveness immediately before switching.
kill -0 "$pid" 2>/dev/null || exit 0
previous=$(focused_workspace 2>/dev/null) || exit 0
[[ "$previous" == "$initial" && "$previous" != "$target" ]] || exit 0
echo "VacuumTube initialization: briefly showing workspace $target (DIAL returned 404)"
switched=true
if ! switch_workspace "$target"; then
    echo "VacuumTube initialization: workspace switch failed" >&2
    exit 0
fi

# Always restore on readiness, timeout, or normal termination, unless
# the user/HA has already moved focus to another workspace.
deadline=$((SECONDS + 15))
for ((attempt=0; attempt<15 && SECONDS<deadline; attempt++)); do
    kill -0 "$pid" 2>/dev/null || exit 0
    current=$(focused_workspace 2>/dev/null) || exit 0
    [[ "$current" == "$target" ]] || exit 0
    if [[ "$(ready_code)" == 200 ]]; then
        echo "VacuumTube initialization: DIAL ready"
        exit 0
    fi
    sleep 1
done
echo "VacuumTube initialization: timed out waiting for DIAL readiness" >&2
