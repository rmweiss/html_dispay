package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const (
	workspaceSetTopic = "html-display/workspace/set"
	workspaceSelectionTopic = "html-display/workspace/selection"
	workspaceCurrentTopic = "html-display/workspace/current"
	workspaceAvailabilityTopic = "html-display/workspace/availability"
)

type workspaceOption struct {
	Number int `json:"number"`
	Label string `json:"label"`
}

type workspaceInfo struct {
	Number int `json:"num"`
	Name string `json:"name"`
	Focused bool `json:"focused"`
}

type workspaceController struct {
	executable string
	options []workspaceOption
}

func newWorkspaceController(executable, rawOptions string) (*workspaceController, error) {
	var options []workspaceOption
	if err := json.Unmarshal([]byte(rawOptions), &options); err != nil {
		return nil, fmt.Errorf("invalid workspace options: %w", err)
	}
	if len(options) == 0 {
		return nil, fmt.Errorf("at least one workspace option is required")
	}
	numbers, labels := map[int]bool{}, map[string]bool{}
	for _, option := range options {
		if option.Number <= 0 || numbers[option.Number] ||
			option.Label == "" || strings.TrimSpace(option.Label) != option.Label ||
			option.Label == "None" || labels[option.Label] {
			return nil, fmt.Errorf("invalid or duplicate workspace option: %+v", option)
		}
		numbers[option.Number], labels[option.Label] = true, true
	}
	return &workspaceController{executable: executable, options: options}, nil
}

func (w *workspaceController) labels() []string {
	labels := make([]string, 0, len(w.options))
	for _, option := range w.options {
		labels = append(labels, option.Label)
	}
	return labels
}

func (w *workspaceController) selection(number int) string {
	for _, option := range w.options {
		if option.Number == number {
			return option.Label
		}
	}
	// Home Assistant MQTT select uses the literal None to clear its state.
	return "None"
}

func (w *workspaceController) number(label string) (int, error) {
	for _, option := range w.options {
		if option.Label == label {
			return option.Number, nil
		}
	}
	return 0, fmt.Errorf("unknown workspace option %q", label)
}

func parseFocusedWorkspace(data []byte) (workspaceInfo, error) {
	var workspaces []workspaceInfo
	if err := json.Unmarshal(data, &workspaces); err != nil {
		return workspaceInfo{}, err
	}
	var focused workspaceInfo
	count := 0
	for _, workspace := range workspaces {
		if workspace.Focused {
			focused = workspace
			count++
		}
	}
	if count != 1 || focused.Name == "" {
		return workspaceInfo{}, fmt.Errorf("expected exactly one focused workspace")
	}
	return focused, nil
}

func (w *workspaceController) run(ctx context.Context, socket string, args ...string) ([]byte, error) {
	return exec.CommandContext(ctx, w.executable, append([]string{"-s", socket, "-r"}, args...)...).Output()
}

// Resolve the live compositor, like the VacuumTube initialization helper.
// Never select an arbitrary session if more than one is responding.
func (w *workspaceController) focused(ctx context.Context) (string, workspaceInfo, error) {
	if socket := os.Getenv("SWAYSOCK"); socket != "" {
		data, err := w.run(ctx, socket, "-t", "get_workspaces")
		if err != nil {
			return "", workspaceInfo{}, err
		}
		workspace, err := parseFocusedWorkspace(data)
		return socket, workspace, err
	}
	runtime := os.Getenv("XDG_RUNTIME_DIR")
	if runtime == "" {
		runtime = filepath.Join("/run/user", strconv.Itoa(os.Getuid()))
	}
	sockets, err := filepath.Glob(filepath.Join(runtime, "sway-ipc.*.sock"))
	if err != nil {
		return "", workspaceInfo{}, err
	}
	var socket string
	var focused workspaceInfo
	for _, candidate := range sockets {
		info, err := os.Stat(candidate)
		if err != nil || info.Mode()&os.ModeSocket == 0 {
			continue
		}
		data, err := w.run(ctx, candidate, "-t", "get_workspaces")
		if err != nil {
			continue
		}
		workspace, err := parseFocusedWorkspace(data)
		if err != nil {
			continue
		}
		if socket != "" {
			return "", workspaceInfo{}, fmt.Errorf("multiple active Sway sessions")
		}
		socket, focused = candidate, workspace
	}
	if socket == "" || ctx.Err() != nil {
		return "", workspaceInfo{}, fmt.Errorf("no unambiguous active Sway session")
	}
	return socket, focused, nil
}

func (w *workspaceController) get() (workspaceInfo, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	_, workspace, err := w.focused(ctx)
	return workspace, err
}

func parseWorkspaceCommand(data []byte) error {
	var results []struct {
		Success bool `json:"success"`
		Error string `json:"error"`
	}
	if err := json.Unmarshal(data, &results); err != nil {
		return err
	}
	if len(results) == 0 {
		return fmt.Errorf("empty Sway command response")
	}
	for _, result := range results {
		if !result.Success {
			return fmt.Errorf("Sway rejected workspace command: %s", result.Error)
		}
	}
	return nil
}

func (w *workspaceController) set(label string) error {
	number, err := w.number(label)
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	socket, _, err := w.focused(ctx)
	if err != nil {
		return err
	}
	data, err := w.run(ctx, socket, "workspace --no-auto-back-and-forth number "+strconv.Itoa(number))
	if err != nil {
		return err
	}
	return parseWorkspaceCommand(data)
}
