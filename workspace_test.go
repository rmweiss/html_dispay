package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestWorkspaceOptions(t *testing.T) {
	w, err := newWorkspaceController("swaymsg", `[{"number":1,"label":"Chromium"},{"number":4,"label":"VacuumTube"}]`)
	if err != nil { t.Fatal(err) }
	if n, err := w.number("VacuumTube"); n != 4 || err != nil { t.Fatalf("number = %d, %v", n, err) }
	if got := w.selection(1); got != "Chromium" { t.Fatal(got) }
	if got := w.selection(3); got != "None" { t.Fatal(got) }
	if _, err := w.number("1; exec evil"); err == nil { t.Fatal("unknown option accepted") }
	for _, raw := range []string{
		`[]`, `null`, `[{"number":0,"label":"x"}]`,
		`[{"number":1,"label":"None"}]`,
		`[{"number":1,"label":"x"},{"number":1,"label":"y"}]`,
		`[{"number":1,"label":"x"},{"number":2,"label":"x"}]`,
	} {
		if _, err := newWorkspaceController("swaymsg", raw); err == nil { t.Fatalf("accepted %s", raw) }
	}
}

func TestFocusedWorkspace(t *testing.T) {
	info, err := parseFocusedWorkspace([]byte(`[{"num":1,"name":"1","focused":false},{"num":2,"name":"2: video","focused":true}]`))
	if err != nil || info.Number != 2 || info.Name != "2: video" { t.Fatalf("%+v %v", info, err) }
	for _, raw := range []string{
		`[]`, `[{"name":"1","focused":false}]`, 
		`[{"name":"1","focused":true},{"name":"2","focused":true}]`, `not-json`,
	} {
		if _, err := parseFocusedWorkspace([]byte(raw)); err == nil { t.Fatalf("accepted %s", raw) }
	}
}

func TestWorkspaceCommandResult(t *testing.T) {
	if err := parseWorkspaceCommand([]byte(`[{"success":true}]`)); err != nil { t.Fatal(err) }
	for _, raw := range []string{`[]`, `[{"success":false,"error":"failure"}]`, `not-json`} {
		if err := parseWorkspaceCommand([]byte(raw)); err == nil { t.Fatalf("accepted %s", raw) }
	}
}

func TestWorkspaceBackend(t *testing.T) {
	t.Setenv("SWAYSOCK", "/test/sway.sock")
	dir := t.TempDir()
	script := filepath.Join(dir, "swaymsg")
	// Simulate the exact raw IPC output and reject unexpected arguments.
	if err := os.WriteFile(script, []byte(`#!/bin/sh
[ "$1" = "-s" ] && [ "$2" = "/test/sway.sock" ] && [ "$3" = "-r" ] || exit 1
case "$4" in
  -t) [ "$5" = "get_workspaces" ] || exit 1
      printf '%s' '[{"num":1,"name":"1","focused":true}]' ;;
  "workspace --no-auto-back-and-forth number 2") printf '%s' '[{"success":true}]' ;;
  *) exit 1 ;;
esac
`), 0700); err != nil {
		t.Fatal(err)
	}
	w, err := newWorkspaceController(script, `[{"number":1,"label":"Chromium"},{"number":2,"label":"VacuumTube"}]`)
	if err != nil {
		t.Fatal(err)
	}
	if err := w.set("VacuumTube"); err != nil {
		t.Fatal(err)
	}
	// Actual state, not the last requested state.
	info, err := w.get()
	if err != nil || info.Number != 1 {
		t.Fatalf("observed %+v, %v", info, err)
	}
}
