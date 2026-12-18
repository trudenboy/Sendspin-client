---
title: Architecture
description: How the bridge routes playback and capture, manages players and publishes live state.
---

## Audio paths

A **player** receives audio from Music Assistant. A **source** supplies audio to Music Assistant. A Bluetooth pairing only links two devices. The player or source determines which way audio travels.

```mermaid
flowchart TB
  Phone["Phone or laptop"] -->|A2DP| Input["Host audio input"]
  Mic["Line input or headset mic"] --> Input
  Input --> Capture["Sendspin source"]
  Capture -->|Sendspin| MA["Music Assistant"]
  MA -->|Sendspin| A["Player A"]
  MA -->|Sendspin| B["Player B"]
  A --> PA["Bluetooth output"] -->|A2DP| Speaker["Speaker"]
  B --> Local["Local output"] --> DAC["USB DAC or HDMI"]
```

The source client reports signal presence through `line_sense`. Music Assistant requests capture, buffers the stream and routes it to a compatible player or group. A headset switches from A2DP to HFP during microphone capture. Playback on that headset pauses until its music profile returns.

## Processes and responsibilities

```mermaid
flowchart TB
  UI["Vue 3"] <-->|HTTP / SSE| API["FastAPI · /api/v1"]
  HA["Home Assistant"] <-->|REST / SSE| API
  API --> App["Application services"]
  App <--> Store["config.json · v6"]
  App <--> Life["Player lifecycle"]
  Life <-->|D-Bus| BlueZ["BlueZ"]
  Life <-->|JSON lines| Daemon["Playback subprocess per player"]
  Daemon <--> MA["Music Assistant"]
  Daemon --> Gst["GStreamer"] --> Sink["PulseAudio / PipeWire"]
  App <--> MA
```

- `python -m sendspin_bridge` starts `BridgeOrchestrator`. The parent loads configuration, initializes services and manages the lifecycle of each player. BlueZ handles Bluetooth discovery, pairing and connections. PulseAudio or PipeWire exposes audio ports.
- Each player has an isolated Sendspin daemon. Commands and telemetry cross the process boundary as newline-delimited JSON. GStreamer targets the selected sink. A missing USB output leaves its player unavailable until the matching hardware returns.
- Sendspin carries playback state, artwork, volume and transport controls. The Music Assistant account provides additional functions such as group management. Bluetooth buttons and displays exchange commands and metadata through AVRCP and MPRIS.

### Following a player command

The parent sends `cmd` messages to the player over standard input. The subprocess returns `status`, `log` and `error` records on standard output. `services/ipc/ipc_protocol.py` defines the envelopes and validates `protocol_version`. The current IPC version is 2. Check `ipc_protocol_version` on `GET /api/v1/bridge` after an upgrade. The HTTP API version, IPC version and configuration schema evolve independently.

### Startup and failure isolation

The orchestrator loads the configuration, prepares the audio backend and starts the web and player services. Use `/api/v1/bridge/startup` to follow progress. A healthy HTTP listener only confirms that the service responds. Check each player's Bluetooth connection, selected output and Sendspin link separately. A disabled player keeps its settings. Releasing a speaker pauses automatic management so another source can use it.

## Configuration and identity

Schema 6 stores typed `players` with a stable configuration ID and a `bluetooth_a2dp` or `pulse_sink` backend. `PLAYER_STATE` keeps changing values separately. Use the runtime `id` for API calls and `config_id` to correlate a player with its stored entry. A MAC address identifies Bluetooth hardware only.

The store serializes changes and replaces the file atomically. The reconfiguration service determines whether an edit applies live, restarts an affected player or requires a bridge restart. [Migration and port settings](/sendspin-bt-bridge/configuration/).

## Live events and jobs

```mermaid
sequenceDiagram
  participant UI as Vue
  participant API as FastAPI
  participant BT as BlueZ
  UI->>API: GET /api/v1/events
  API-->>UI: status
  UI->>API: POST /api/v1/bluetooth/scans
  API-->>UI: 202 + job
  API->>BT: StartDiscovery
  BT-->>API: Devices
  API-->>UI: job
  UI->>API: GET /api/v1/jobs/{job_id}
  API-->>UI: status + result
```

The event hub builds a shared snapshot on changes. The Vue app consumes SSE. WebSocket clients can use the same event envelope. Hardware, logs and input levels have separate subscriptions. A job may fail after acceptance. Inspect its final state before scheduling another action. [API reference](/sendspin-bt-bridge/api/).

## Synchronization and recovery

Music Assistant calibrates acoustic delay. The optional playout engine compares scheduled samples with the output clock. The SBC air sensor estimates when packets leave the host. In correction mode the bridge targets zero host offset. Repeated output starvation can trigger fallback to standard playback. Diagnostics explains why. [Timing guide](/sendspin-bt-bridge/group-sync-tuning/).

## Access and deployment

Standalone deployments expose the web listener. The add-on uses Supervisor Ingress. Browser writes use CSRF tokens. Scripts can authenticate with bridge bearer tokens. New installations enable AI and MCP. Upgrades preserve existing settings. The Home Assistant integration uses dedicated compatibility routes.

## Source map

| Module | Responsibility |
|---|---|
| `bridge/` | Startup, orchestration and player lifecycle |
| `api/` · `application/` | HTTP, events and operations |
| `services/ipc/` · `services/audio/playout/` | Player processes and timing |
| `services/source/` | Capture and Sendspin source |
| `config/` · `ui/` | Configuration schema and web app |
