# Sendspin Bluetooth Bridge (Beta)

## About

![Beta channel notice](https://img.shields.io/badge/Beta%20channel-Experimental-ef4444?style=for-the-badge&labelColor=991b1b&color=ef4444)

**Beta channel notice:** This Home Assistant addon variant tracks the `beta` image lane. Install this variant from the store to receive Beta builds; the bridge UI only indicates the installed track, while switching tracks still happens in the Home Assistant store.

The Sendspin Bluetooth Bridge addon connects
[Music Assistant](https://music-assistant.io/) to Bluetooth speakers via the
Sendspin protocol. It streams audio over Bluetooth A2DP, turning any paired
Bluetooth speaker into a fully controllable Music Assistant player—with volume
control, play/pause, and multi-room grouping.

Each speaker runs as an isolated subprocess with its own PulseAudio context,
ensuring correct audio routing even with multiple speakers connected
simultaneously.

## Installation

1. In Home Assistant go to **Settings → Add-ons → Add-on Store**.
2. Click the **⋮** menu (top-right) and select **Repositories**.
3. Add the repository URL:

   ```text
   https://github.com/trudenboy/sendspin-bt-bridge
   ```

4. Close the dialog—**Sendspin Bluetooth Bridge (Beta)** now appears in the store.
5. Click it, then click **Install**.

## Requirements

| Requirement | Details |
|---|---|
| **HA installation type** | Home Assistant OS or Home Assistant Supervised |
| **Bluetooth adapter** | Built-in or USB dongle visible to the host |
| **Bluetooth speaker(s)** | Pair in the bridge after starting the add-on |
| **Music Assistant** | Version 2.11 with the Sendspin provider enabled |

### Supported architectures

| Architecture | Example hardware |
|---|---|
| `aarch64` | Raspberry Pi 4 / 5, Home Assistant Green, Home Assistant Yellow |
| `amd64` | Intel/AMD x86-64 NUCs, Proxmox VMs |
| `armv7` | Stable image only. Limit simultaneous playback on low-memory boards. |

## Quick Start

1. **Start the addon** and open the sidebar UI.
2. **Add your speaker in the web interface**: put the speaker in pairing mode,
   then scan, pair and add it there. The addon's Configuration tab does not
   list speakers.
3. **Set `sendspin_server`** to the IP of your Music Assistant instance, or
   leave `auto` to discover it via mDNS (recommended).
4. **Follow the header onboarding checklist** in the sidebar UI; it points to
   the next safe setup step.
5. **Open Settings → Music Assistant** to connect or reconfigure MA. In
   addon mode, "Sign in with Home Assistant" can create or reuse the token for
   you.
6. The speaker now appears as a player in Music Assistant—stream away!

## Update channels in Home Assistant

Home Assistant packaging now uses the **installed add-on track** as the only real channel selector:

| Concept | What it means | How it changes |
|---|---|---|
| **Installed add-on track** | The actual add-on variant installed from the HA store (`stable`, `RC`, or `Beta`). This determines the add-on slug, branding, default player listen-port base, startup policy, and update lane. | Install or switch the matching add-on variant in the HA store. |
| **Bridge UI indication** | The bridge web UI shows which track is installed and explains how updates work for that track. | Read-only indication; switching tracks still happens in the HA store. |

### Published add-on variants

| Track | Repository directory | Add-on slug | Ingress | Default player port base | Startup default |
|---|---|---|---|---|---|
| **Stable** | `ha-addon/` | `sendspin_bt_bridge` | Automatic | `8928` | `auto` |
| **RC** | generated `ha-addon-rc/` | `sendspin_bt_bridge_rc` | Automatic | `9028` | `manual` |
| **Beta** | generated `ha-addon-beta/` | `sendspin_bt_bridge_beta` | Automatic | `9128` | `manual` |

Important:

- this checked-in `ha-addon/` directory is the **stable** source surface; prerelease variants are generated into `ha-addon-rc/` and `ha-addon-beta/`
- stable / RC / Beta variants can run side by side on one HAOS host because they use different default HA ingress ports assigned by Supervisor and distinct player listen-port ranges
- stable starts automatically after host boot; RC/Beta default to manual start so prerelease builds stay opt-in
- do **not** configure the same Bluetooth speaker in more than one variant at the same time
- do **not** let multiple variants manage the same Bluetooth adapter unless you intentionally isolate devices and ports
- if you set a manual `base_listen_port` override, keep it unique across variants

## Configuration

### General options

| Option | Type | Default | Description |
|---|---|---|---|
| `sendspin_server` | string | `auto` | Hostname or IP of the Music Assistant server. `auto` uses mDNS discovery (recommended). |
| `sendspin_port` | port | `8927` | WebSocket port exposed by the MA Sendspin provider. Only change if you run multiple MA instances or use a custom port. |
| `base_listen_port` | port | _(track default)_ | Optional starting port for auto-assigned Sendspin player listeners. Defaults are `8928` (stable), `9028` (RC), and `9128` (beta). |
| `bridge_name` | string | _(empty)_ | Custom name for this bridge instance. When empty the system hostname is used automatically. |
| `tz` | string | _(empty)_ | IANA timezone (e.g. `Europe/London`, `America/New_York`). Leave empty to inherit the Home Assistant system timezone. |
| `log_level` | list | `info` | Logging verbosity: `info` or `debug`. Use `debug` when troubleshooting. |

Audio tuning (PulseAudio latency, codec preference, reconnect interval) and Music Assistant credentials are managed in the bridge's web UI: add-on options set the bridge up before its UI is reachable.

The Music Assistant panel is reconfigurable: you can return to
**Settings → Music Assistant** at any time to reconnect the bridge, point
it at a different MA instance, or refresh a stale token without rebuilding your
Bluetooth device list.

### Bluetooth devices

Speakers are not configured in the addon's Configuration tab. Add, change and
remove them in the bridge's web interface (scan, pair, add); per-speaker
options such as the player name, adapter, static delay, listen port, keep-alive
and enabled state are edited there too. Speakers set up earlier are kept when
you update the addon.

### Bluetooth adapters

The bridge detects adapters automatically. To assign a speaker to a specific
adapter, edit the speaker in the bridge web interface.

## Port strategy and addon tracks

### Addon tracks

The Home Assistant addon track is the variant you actually installed (`stable`, `RC`, or `Beta` when published).
That installed variant determines the update lane. The bridge web UI only indicates the current track and the
appropriate update instructions.

### Default ports by addon track

When multiple addon variants are installed on the same HAOS host, they use different default ports to reduce collisions:

| Track | Ingress port | Default base listen port |
|---|---|---|
| Stable | Automatic | `8928` |
| RC | Automatic | `9028` |
| Beta | Automatic | `9128` |

### Manual port overrides

- Supervisor assigns the Home Assistant Ingress port dynamically. You cannot remap the Ingress port from addon config.
- Leave `base_listen_port` empty unless you need to shift the whole device-port range for this addon instance.
- Use per-device `listen_port` only for targeted exceptions.

> Do **not** configure the same Bluetooth speaker in more than one addon variant at the same time. Port separation avoids listener conflicts, but it cannot safely share a physical speaker across multiple active addon instances.

## Multi-Speaker Setup

Each Bluetooth speaker is added in the bridge's web interface and appears as
its own player in Music Assistant.

**Tips for multi-speaker setups:**

- Give each speaker a distinct player name so they are easy to identify in MA.
- If speakers are on different Bluetooth adapters, choose the adapter for
  each speaker in the web interface to avoid contention.
- Open **Groups → Calibrate in Music Assistant** for acoustic measurements. Use **Tune by ear** for manual adjustments. Review the Timing tab after changing codec, sample rate or adapter.

- On low-power hardware (RPi 3 / armv7), enable **Prefer SBC codec** in the web UI and limit
  the number of simultaneous speakers to avoid CPU saturation.

## Web Interface

The addon includes a built-in web UI accessible from the Home Assistant
sidebar via **Ingress** (click the addon name in the sidebar).

- **Devices** lists sources and outputs. **Add device** offers Bluetooth speakers, local audio outputs and audio sources. Enable **Settings → Audio source** to send phone or line-in audio into Music Assistant.
- **Groups** offers calibration and live timing adjustments.
- **Settings** controls accounts, backups, audio and Home Assistant integration. Sign in through Home Assistant or use a Music Assistant token. The add-on form is for startup settings.
- **Diagnostics** separates Bluetooth, audio link and account problems. The Guided Troubleshooter works without AI. Enable the assistant or MCP independently in **Settings → MCP & AI agents**.
- **Hardware** shows adapters, pairings, audio profiles, inputs and outputs.

[Illustrated guide](https://trudenboy.github.io/sendspin-bt-bridge/web-ui/) · [Русская документация](https://trudenboy.github.io/sendspin-bt-bridge/ru/web-ui/)

## Home Assistant integration (v2.65.0+)

Two transports for direct HA control:

- **MQTT discovery** — install the official Mosquitto add-on, then in
  the bridge **Home Assistant** panel click *Auto-detect MQTT add-on*,
  select **MQTT** and save. Speakers appear in HA under
  *Settings → Devices → MQTT*, automatically merged into the same
  device card Music Assistant already created.
- **Custom integration via HACS** — add this repository as a HACS
  custom repository (category *Integration*), install **Sendspin BT
  Bridge**, restart HA. mDNS auto-discovers the bridge and on HAOS the
  pairing is one-click via the Supervisor proxy.

Neither transport duplicates Music Assistant's `media_player` surface
— they only add what MA doesn't know about: BT signal strength,
battery, sync health, idle behaviour, and BT-level commands like
reconnect / wake / full reset.

See the full [Home Assistant Integration documentation](https://trudenboy.github.io/sendspin-bt-bridge/home-assistant-integration/)
for the entity catalog and example automations.

## Onboarding, recovery, and support

- The onboarding checklist walks through Bluetooth access, audio backend
  readiness, first-sink verification, Music Assistant auth, and latency review.
- Recovery guidance highlights safe next actions such as reconnect, re-pair, or
  reclaim Bluetooth management after an auto-release threshold is hit.
- **Release** temporarily frees the speaker for another Bluetooth source
  without deleting the device entry. **Reclaim** resumes bridge
  management, and the released state persists across restarts.
- **File Bug Report** downloads masked diagnostics and opens GitHub with a
  suggested description prefilled from diagnostics, recovery hints, and recent
  issue logs.

## Troubleshooting

### Speaker not connecting

1. Check **Hardware → Bluetooth** for the adapter, pairing and connection.
2. Disconnect other sources that reconnect automatically. Power on the speaker and retry the connection.
3. Use **Diagnostics → Troubleshoot** before removing a pairing.

### No audio

Check the Music Assistant player, mute state and volume. Under **Hardware → Audio**, verify the selected output. For Bluetooth check that A2DP is active. After using a headset microphone, stop capture and retry A2DP if needed.

### High CPU usage

1. Enable **Prefer SBC codec** (Settings → Audio) to use the lightest Bluetooth audio codec.
2. In Music Assistant, set the Sendspin player output format to
   **PCM 44.1 kHz / 16-bit** (instead of higher sample rates or 24-bit).
3. Reduce the number of simultaneous speakers on armv7 / low-power hardware.

### Speaker disconnects frequently

1. Lower **Bluetooth check interval** (Settings → Bluetooth, e.g. `5`) for faster reconnect detection.
2. Move the speaker closer to the Bluetooth adapter or reduce interference
   from Wi-Fi / USB 3.0 devices.
3. Set a positive `keepalive_interval` on the device to prevent the speaker
   from entering standby during silence. Values below 30 seconds are raised to
   30 seconds.
4. If using a USB Bluetooth dongle, try a different USB port (avoid USB 3.0
   ports that share the 2.4 GHz band).

### Addon fails to start

1. Confirm your HA installation type is **OS** or **Supervised**—the addon
   requires host-level D-Bus and Bluetooth access not available in Container
   or Core installations.
2. Check the Log tab for error messages about missing D-Bus or PulseAudio
   sockets.
3. If running **HA Supervised on Ubuntu 24.04+**, the host AppArmor may block
   Bluetooth access. Update to v2.52.0+ — the addon's AppArmor profile now
   includes `dbus` and `network raw` rules required by Ubuntu's strict defaults.

## Known Issues & Limitations

- **Bluetooth permissions.** The add-on requests `NET_ADMIN` and
  `NET_RAW` capabilities for Bluetooth stack access.
- **Host network mode.** Required for mDNS auto-discovery of Music Assistant
  and for correct PulseAudio/PipeWire socket communication.
- **Initial playback delay.** The first play command may have a brief delay
  (~1–3 s) while the Bluetooth A2DP audio channel is established.
- **armv7 memory constraints.** Raspberry Pi 3 has limited RAM; running more
  than 2–3 speakers simultaneously may cause instability.
- **Bluetooth pairing** and **Sendspin pairing** are independent. Confirm both if Music Assistant cannot start playback.

## Support

- **GitHub Issues:**
  <https://github.com/trudenboy/sendspin-bt-bridge/issues>
- **Documentation:**
  <https://trudenboy.github.io/sendspin-bt-bridge>
- **Discord:** Music Assistant server —
  look for the Sendspin / Bluetooth channel
