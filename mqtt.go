package main

import (
	"encoding/json"
	"fmt"
	"log"
	"net"
	"net/url"
 "strconv"
	"strings"
	"sync"
	"time"

	mqtt "github.com/eclipse/paho.mqtt.golang"
)

const (
	mqttQoS            byte = 1
	mqttIPTopic             = "html-display/network/ip"
	mqttHeartbeatTopic      = "html-display/status/heartbeat"
	mqttHADiscovery         = "homeassistant/device/html-display/config"
	mqttHeartbeatInterval   = 5 * time.Second
)

type mqttController struct {
	client        mqtt.Client
	pageTopic     string
	heartbeatStop chan struct{}
	workspaceCommands chan string
	workspaceRefresh chan struct{}
	workspaceDone chan struct{}

	echoMu      sync.Mutex
	pendingEcho map[string]int
}

func startMQTT(broker, pageTopic string, setPage func(string) error, brightness *brightnessController, volume *volumeController, workspace *workspaceController) (*mqttController, error) {
	if strings.TrimSpace(pageTopic) == "" {
		return nil, fmt.Errorf("MQTT page topic must not be empty")
	}

	controller := &mqttController{
		pageTopic:     pageTopic,
		heartbeatStop: make(chan struct{}),
		pendingEcho:   make(map[string]int),
	}

	opts := mqtt.NewClientOptions().
		AddBroker(broker).
		SetClientID("html-display").
		SetAutoReconnect(true).
		SetConnectRetry(true).
		SetConnectRetryInterval(5 * time.Second)

	if workspace != nil {
		controller.workspaceCommands = make(chan string, 16)
		controller.workspaceRefresh = make(chan struct{}, 1)
		controller.workspaceDone = make(chan struct{})
		opts.SetWill(workspaceAvailabilityTopic, "offline", mqttQoS, true)
	}

	opts.OnConnect = func(client mqtt.Client) {
		log.Printf("MQTT connected to %s", broker)

		if ip, err := localIPv4ForBroker(broker); err != nil {
			log.Printf("could not determine local IP for MQTT metadata: %v", err)
		} else {
			token := client.Publish(mqttIPTopic, mqttQoS, true, ip)
			if token.Wait() && token.Error() != nil {
				log.Printf("could not publish MQTT IP address: %v", token.Error())
			} else {
				log.Printf("published retained MQTT IP address %s to %s", ip, mqttIPTopic)
			}
		}

		if err := publishHomeAssistantDiscovery(client, pageTopic, brightness, volume, workspace); err != nil {
			log.Printf("could not publish Home Assistant discovery: %v", err)
		}

		token := client.Subscribe(pageTopic, mqttQoS, func(_ mqtt.Client, message mqtt.Message) {
			url := strings.TrimSpace(string(message.Payload()))
			if url == "" {
				log.Printf("ignoring empty MQTT page URL on %s", pageTopic)
				return
			}

			if controller.consumeEcho(url) {
				log.Printf("ignoring self-published MQTT page URL: %s", url)
				return
			}

			log.Printf("MQTT page request on %s: %s", pageTopic, url)
			if err := setPage(url); err != nil {
				log.Printf("MQTT navigation failed for %q: %v", url, err)
			}
		})
		if token.Wait() && token.Error() != nil {
			log.Printf("could not subscribe to MQTT page topic %s: %v", pageTopic, token.Error())
			return
		}
		log.Printf("subscribed to MQTT page topic %s", pageTopic)
		if workspace != nil {
			controller.subscribeWorkspace(client)
		}
  if brightness != nil {
   // Publish actual state before subscribing to commands (which may be retained).
   if err := controller.publishBrightness(brightness.get()); err != nil {
    log.Printf("could not publish software brightness state: %v", err)
   }
   tok := client.Subscribe(brightnessSetTopic, mqttQoS, func(_ mqtt.Client, message mqtt.Message) {
    requested, err := strconv.Atoi(strings.TrimSpace(string(message.Payload())))
    if err != nil || requested < 10 || requested > 100 {
     log.Printf("invalid brightness MQTT command %q", string(message.Payload()))
     return
    }
    if err := brightness.set(requested); err != nil {
     log.Printf("software brightness command failed: %v", err)
     return
    }
    if err := controller.publishBrightness(requested); err != nil {
     log.Printf("could not publish software brightness state: %v", err)
    }
   })
   if tok.Wait() && tok.Error() != nil { log.Printf("could not subscribe to brightness topic: %v", tok.Error()) }
  }
  if volume != nil {
   // Commands are not retained, so a stale volume cannot override the real sink.
   if current, err := volume.get(); err != nil {
    log.Printf("HDMI volume unavailable: %v", err)
   } else if err := controller.publishVolume(current); err != nil {
    log.Printf("could not publish HDMI volume: %v", err)
   }
   tok := client.Subscribe(volumeSetTopic, mqttQoS, func(_ mqtt.Client, message mqtt.Message) {
    requested, err := strconv.Atoi(strings.TrimSpace(string(message.Payload())))
    if err != nil || requested < 0 || requested > 100 {
     log.Printf("invalid HDMI volume command %q", string(message.Payload()))
     return
    }
    actual, err := volume.set(requested)
    if err != nil { log.Printf("HDMI volume command failed: %v", err); return }
    if err := controller.publishVolume(actual); err != nil { log.Printf("could not publish HDMI volume state: %v", err) }
   })
   if tok.Wait() && tok.Error() != nil { log.Printf("could not subscribe to HDMI volume topic: %v", tok.Error()) }
  }
	}

	opts.OnConnectionLost = func(_ mqtt.Client, err error) {
		log.Printf("MQTT connection lost: %v", err)
	}

	client := mqtt.NewClient(opts)
	controller.client = client

	token := client.Connect()
	if token.Wait() && token.Error() != nil {
		return nil, token.Error()
	}

	go controller.runHeartbeat()
	if workspace != nil {
		go controller.watchWorkspace(workspace)
	}
 if volume != nil { go controller.watchVolume(volume) }

	return controller, nil
}

func (m *mqttController) runHeartbeat() {
	publish := func() {
		if !m.client.IsConnected() {
			return
		}
		token := m.client.Publish(mqttHeartbeatTopic, mqttQoS, false, "ON")
		if token.Wait() && token.Error() != nil {
			log.Printf("could not publish MQTT heartbeat: %v", token.Error())
		}
	}

	publish()
	ticker := time.NewTicker(mqttHeartbeatInterval)
	defer ticker.Stop()

	for {
		select {
		case <-ticker.C:
			publish()
		case <-m.heartbeatStop:
			return
		}
	}
}

func publishHomeAssistantDiscovery(client mqtt.Client, pageTopic string, brightness *brightnessController, volume *volumeController, workspace *workspaceController) error {
	payload := map[string]any{
		"o": map[string]any{
			"name": "html-display",
		},
		"dev": map[string]any{
			"ids":  "html-display",
			"name": "HTML Display",
		},
		"cmps": map[string]any{
			"url": map[string]any{
				"p":             "text",
				"name":          "URL",
				"unique_id":     "html_display_url",
				"command_topic": pageTopic,
				"state_topic":   pageTopic,
				"retain":        true,
			},
			"ip": map[string]any{
				"p":               "sensor",
				"name":            "IP Address",
				"unique_id":       "html_display_ip",
				"state_topic":     mqttIPTopic,
				"entity_category": "diagnostic",
			},
			"online": map[string]any{
				"p":               "binary_sensor",
				"name":            "Online",
				"unique_id":       "html_display_online",
				"state_topic":     mqttHeartbeatTopic,
				"payload_on":      "ON",
				"expire_after":    15,
				"entity_category": "diagnostic",
			},
		},
	}

if brightness != nil {
  payload["cmps"].(map[string]any)["software_brightness"] = map[string]any{
   "p": "number",
   "name": "Software Brightness",
   "unique_id": "html_display_software_brightness",
   "command_topic": brightnessSetTopic,
   "state_topic": brightnessStateTopic,
   "min": 10,
   "max": 100,
   "step": 1,
   "unit_of_measurement": "%",
   "icon": "mdi:brightness-6",
  }
 }

 if volume != nil {
  payload["cmps"].(map[string]any)["hdmi_volume"] = map[string]any{
   "p": "number",
   "name": "HDMI Volume",
   "unique_id": "html_display_hdmi_volume",
   "command_topic": volumeSetTopic,
   "state_topic": volumeStateTopic,
   "min": 0, "max": 100, "step": 1,
   "unit_of_measurement": "%",
   "icon": "mdi:volume-high",
   "mode": "slider",
  }
 }
 if workspace != nil {
  for key, component := range workspaceDiscovery(workspace) {
   payload["cmps"].(map[string]any)[key] = component
  }
 }
 body, err := json.Marshal(payload)
	if err != nil {
		return err
	}

	token := client.Publish(mqttHADiscovery, mqttQoS, true, body)
	if token.Wait() && token.Error() != nil {
		return token.Error()
	}
	log.Printf("published retained Home Assistant discovery to %s", mqttHADiscovery)
	return nil
}

func localIPv4ForBroker(broker string) (string, error) {
	u, err := url.Parse(broker)
	if err != nil {
		return "", err
	}

	host := u.Host
	if host == "" {
		return "", fmt.Errorf("MQTT broker URL has no host")
	}
	if _, _, err := net.SplitHostPort(host); err != nil {
		host = net.JoinHostPort(u.Hostname(), "1883")
	}

	conn, err := net.Dial("udp4", host)
	if err != nil {
		return "", err
	}
	defer conn.Close()

	local, ok := conn.LocalAddr().(*net.UDPAddr)
	if !ok || local.IP == nil {
		return "", fmt.Errorf("could not determine local IPv4 address")
	}
	return local.IP.String(), nil
}

func (m *mqttController) markEcho(url string) {
	m.echoMu.Lock()
	defer m.echoMu.Unlock()
	m.pendingEcho[url]++
}

func (m *mqttController) consumeEcho(url string) bool {
	m.echoMu.Lock()
	defer m.echoMu.Unlock()

	count := m.pendingEcho[url]
	if count == 0 {
		return false
	}
	if count == 1 {
		delete(m.pendingEcho, url)
	} else {
		m.pendingEcho[url] = count - 1
	}
	return true
}

func (m *mqttController) discardEcho(url string) {
	m.echoMu.Lock()
	defer m.echoMu.Unlock()

	count := m.pendingEcho[url]
	if count <= 1 {
		delete(m.pendingEcho, url)
	} else {
		m.pendingEcho[url] = count - 1
	}
}

func (m *mqttController) publishPage(url string) error {
	m.markEcho(url)
	token := m.client.Publish(m.pageTopic, mqttQoS, true, url)
	if token.Wait() && token.Error() != nil {
		m.discardEcho(url)
		return token.Error()
	}
	log.Printf("published retained MQTT page URL to %s", m.pageTopic)
	return nil
}

func (m *mqttController) close() {
	if m == nil || m.client == nil {
		return
	}
	close(m.heartbeatStop)
	if m.workspaceDone != nil {
		<-m.workspaceDone
		if m.client.IsConnectionOpen() {
			_ = m.publishWorkspace(workspaceAvailabilityTopic, "offline")
		}
	}
	m.client.Disconnect(250)
}

func (m *mqttController) publishBrightness(value int) error {
 token := m.client.Publish(brightnessStateTopic, mqttQoS, true, strconv.Itoa(value))
 if !token.Wait() { return fmt.Errorf("MQTT publish did not complete") }
 return token.Error()
}

func (m *mqttController) publishVolume(value int) error {
 token := m.client.Publish(volumeStateTopic, mqttQoS, true, strconv.Itoa(value))
 if !token.Wait() { return fmt.Errorf("HDMI volume publish did not complete") }
 return token.Error()
}

// Polling also catches manual wpctl changes. Publish only changes to avoid
// unnecessary MQTT traffic and keep Home Assistant synchronized.
func (m *mqttController) watchVolume(volume *volumeController) {
 ticker := time.NewTicker(3 * time.Second)
 defer ticker.Stop()
 last := -1
 for {
  select {
  case <-m.heartbeatStop: return
  case <-ticker.C:
   if !m.client.IsConnected() { last = -1; continue }
   actual, err := volume.get()
   if err != nil { log.Printf("HDMI volume poll failed: %v", err); continue }
   if actual != last {
    if err := m.publishVolume(actual); err != nil { log.Printf("HDMI volume publish failed: %v", err); continue }
    last = actual
   }
  }
 }
}
