package main

import (
	"fmt"
	"log"
	"time"

	mqtt "github.com/eclipse/paho.mqtt.golang"
)

func workspaceDiscovery(w *workspaceController) map[string]any {
	return map[string]any{
		"workspace": map[string]any{
			"p": "select", "name": "Workspace", "unique_id": "html_display_workspace",
			"options": w.labels(), "command_topic": workspaceSetTopic,
			"state_topic": workspaceSelectionTopic, "availability_topic": workspaceAvailabilityTopic,
			"retain": false, "icon": "mdi:monitor-dashboard",
		},
		"current_workspace": map[string]any{
			"p": "sensor", "name": "Current Workspace", "unique_id": "html_display_current_workspace",
			"state_topic": workspaceCurrentTopic, "availability_topic": workspaceAvailabilityTopic,
			"icon": "mdi:monitor",
		},
	}
}

func (m *mqttController) subscribeWorkspace(client mqtt.Client) {
	token := client.Subscribe(workspaceSetTopic, mqttQoS, func(_ mqtt.Client, message mqtt.Message) {
		// Switching is an action, not a retained desired state.
		if message.Retained() {
			log.Print("ignoring retained workspace command")
			return
		}
		select {
		case m.workspaceCommands <- string(message.Payload()):
		default:
			log.Print("workspace command queue full")
		}
	})
	if token.WaitTimeout(3*time.Second) && token.Error() == nil {
		select {
		case m.workspaceRefresh <- struct{}{}:
		default:
		}
	} else {
		log.Printf("workspace command subscription failed: %v", token.Error())
	}
}

func (m *mqttController) publishWorkspace(topic, value string) error {
	token := m.client.Publish(topic, mqttQoS, true, value)
	if !token.WaitTimeout(2*time.Second) {
		return fmt.Errorf("workspace publish timed out on %s", topic)
	}
	return token.Error()
}

// Serialize commands and reads, and report the observed compositor state,
// including external switches. Reconnects republish without changing focus.
func (m *mqttController) watchWorkspace(w *workspaceController) {
	defer close(m.workspaceDone)
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	var last workspaceInfo
	var lastAvailable bool
	var published bool
	var lastPublish time.Time
	read := func(force bool) {
		if !m.client.IsConnectionOpen() {
			published = false
			return
		}
		current, err := w.get()
		available := err == nil
		if !force && published && available == lastAvailable &&
			(!available || current == last) && time.Since(lastPublish) < 5*time.Second {
			return
		}
		if available {
			err = m.publishWorkspace(workspaceCurrentTopic, current.Name)
			if err == nil {
				err = m.publishWorkspace(workspaceSelectionTopic, w.selection(current.Number))
			}
			if err == nil {
				err = m.publishWorkspace(workspaceAvailabilityTopic, "online")
			}
		} else {
			if lastAvailable || !published {
				log.Printf("workspace IPC unavailable: %v", err)
			}
			err = m.publishWorkspace(workspaceAvailabilityTopic, "offline")
		}
		if err != nil {
			log.Printf("workspace MQTT state publish failed: %v", err)
			published = false
			return
		}
		last, lastAvailable, published, lastPublish = current, available, true, time.Now()
	}
	read(true)
	for {
		select {
		case <-m.heartbeatStop:
			return
		case <-m.workspaceRefresh:
			read(true)
		case <-ticker.C:
			read(false)
		case label := <-m.workspaceCommands:
			if !m.client.IsConnectionOpen() {
				continue
			}
			if err := w.set(label); err != nil {
				log.Printf("workspace command failed: %v", err)
			}
			read(true)
		}
	}
}
