---
title: Configuration
description: Connect Music Assistant, migrate to schema 6 and configure players, security and optional services.
---

## First setup

1. In **Settings → General**, give the bridge a distinct name and select the time zone. Turn on **Show technical details** for listener addresses and advanced controls.
2. In **Settings → Music Assistant**, use discovery or select the server. The Sendspin host field takes a host or IP, for example `ma.local`. The Music Assistant web address includes the scheme and web port, for example `http://ma.local:8095`. Sendspin uses its own port, normally `8927`.
3. For Home Assistant sign-in, complete the provider login and any MFA prompt. Alternatively use Music Assistant credentials or a long-lived token from the Music Assistant profile. Check **Music Assistant account** after signing in. [OAuth troubleshooting](/sendspin-bt-bridge/troubleshooting/).
4. [Add a player or source](/sendspin-bt-bridge/devices/). Check the audio link separately from the account. Save settings and follow any restart prompt.

![General settings and navigation](/sendspin-bt-bridge/screenshots/v3/en-settings.png)

## Upgrading from 2.77.x

Back up the configuration directory before upgrading. The bridge converts schema 5 to 6 automatically and attempts to keep the original in `config.v5.bak.json`. Protect this file as it may contain credentials. If conversion fails, keep the original and follow the recovery message. The export under **Settings → Backup** excludes secrets. Keep a separate private backup for disaster recovery.

## Audio and access

- **Audio source** enables capture and pairing with Music Assistant. Choose a destination or let Music Assistant route the stream.
- **Audio** controls playback defaults. Configure idle behaviour, standby, warm hold, format and delay on a player's card. Use **Bridge sync** only for experimental timing checks. [Calibration guide](/sendspin-bt-bridge/group-sync-tuning/).
- **Home Assistant** configures the integration and area mapping. **Security** manages standalone login, sessions, trusted proxies and bridge tokens. Restrict network access when using the direct web listener.
- **MCP & AI agents** contains two independent switches. Both are on for new installations from 3.5.1. Upgrades preserve existing settings. With authentication disabled, MCP permits read-only access without a token. The assistant can use Home Assistant AI or an OpenAI-compatible endpoint. Review what the selected provider will receive. Prompt export works without contacting a model. The MCP wizard uses `/mcp` and scoped tokens. Start with read-only access for status and logs. Revoke unused tokens here.

![Optional MCP and AI settings](/sendspin-bt-bridge/screenshots/v3/en-mcp.png)

## Home Assistant addon options

The Home Assistant **Configuration** tab contains only startup options. Supervisor assigns the Ingress port.

Go to **Settings → Add-ons → Sendspin Bluetooth Bridge → Configuration**.

Core addon options include:

| Option | Purpose |
|---|---|
| **sendspin_server** | Hostname/IP of the Music Assistant server (no scheme prefix, no port, no path — just `192.168.1.11` or `ma.local`), or `auto` for mDNS |
| **sendspin_port** | Sendspin WebSocket port — default `8927` matches Music Assistant's Sendspin provider. Legacy `9000` configs keep working; the bridge probes and auto-shifts if the configured port is closed |
| **base_listen_port** | Starting port for auto-assigned device listeners |
| **bridge_name** | Optional instance label appended to players |
| **tz** | IANA timezone |
| **log_level** | Base logging verbosity |

Manage speakers, adapters, audio and Music Assistant credentials in the bridge web UI. These settings are stored in `config.json` and survive add-on restarts.

## Ports and player settings

Standalone `WEB_HOST` and `WEB_PORT` select the web listener. The default is `0.0.0.0:8080`. For a local reverse proxy on the same host use `127.0.0.1` if only local access is needed. Supervisor assigns Ingress dynamically. The base player ports are 8928 (stable), 9028 (RC) and 9128 (beta) in the add-ons. Give parallel instances separate ranges. Override `listen_port` on an individual player if necessary.

Example of the stored structure. Let the UI assign IDs. Preserve other settings when editing files.

```json
{
  "CONFIG_SCHEMA_VERSION": 6,
  "players": [
    {
      "id": "living-room",
      "name": "Living Room",
      "backend": {"type": "bluetooth_a2dp", "mac": "AA:BB:CC:DD:EE:FF"},
      "listen_port": 8935,
      "start_in_standby": false
    },
    {
      "id": "desk",
      "name": "Desk",
      "backend": {"type": "pulse_sink", "sink": "alsa_output.usb-example.analog-stereo"}
    }
  ]
}
```

Use the real sink name from Hardware. `PLAYER_STATE` stores changing values by configuration ID. See the [configuration schema](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/src/sendspin_bridge/config/schema.json).

## `config.json` reference

### Core keys

| Key | Type | Description |
|---|---|---|
| `SENDSPIN_SERVER` | string | Music Assistant host or `auto` |
| `SENDSPIN_OWN_SERVER_ONLY` | bool | Accept only the bridge's own Music Assistant (from `SENDSPIN_SERVER` or the Music Assistant address, or one on the same machine) when another Music Assistant on the network tries to take a speaker. Default `true` |
| `SENDSPIN_PORT` | integer | Sendspin WebSocket port |
| `WEB_HOST` | string | Bind address for standalone access |
| `SENDSPIN_PAIRING` | boolean | Require pairing before playback |
| `SENDSPIN_SOURCE` | boolean | Enable the experimental Sendspin source |
| `PLAYOUT_SYNC` | string | `off`, `measure` or `loop` |
| `PLAYOUT_RATE` | boolean | Allow gradual playback rate correction |
| `players` | array | Saved player definitions |
| `PLAYER_STATE` | object | Per-player values managed by the bridge |
| `WEB_PORT` | integer or `null` | Optional web UI port override |
| `BASE_LISTEN_PORT` | integer or `null` | Optional base port for auto-assigned device listeners |
| `BRIDGE_NAME` | string | Optional label appended to player names |
| `TZ` | string | IANA timezone |
| `PULSE_LATENCY_MSEC` | integer | Audio buffer latency hint |
| `BT_CHECK_INTERVAL` | integer | Probe interval for Bluetooth recovery |
| `BT_MAX_RECONNECT_FAILS` | integer | Failed reconnect limit, 0 for unlimited |
| `BT_CHURN_THRESHOLD` | integer | Rapid-reconnect churn-isolation threshold; `0` disables |
| `BT_CHURN_WINDOW` | number | Time window in seconds for churn detection (default `300`) |
| `PREFER_SBC_CODEC` | boolean | Lower-CPU codec preference |
| `DISABLE_PA_RESCUE_STREAMS` | boolean | Unload PulseAudio `module-rescue-streams` at startup to prevent sink drift on reconnect |
| `COMPENSATE_OUTPUT_LATENCY` | boolean | Take the audio buffer's latency (`PULSE_LATENCY_MSEC`) out of the playback schedule, so audio leaves the audio server on time. Default `true`; `false` restores the timing before 3.1.0-beta.7 (speakers behind by that latency). Overridden by `SENDSPIN_COMPENSATE_OUTPUT_LATENCY` |
| `PLAYOUT_DIAG` | boolean | Add the sink's own audio clock rate to the `Clock diag:` log line. Playback is unchanged. Default `false`. Overridden by `SENDSPIN_PLAYOUT_DIAG` |
| `EXPERIMENTAL_AIR_SENSOR` | boolean | Experimental air sensor: measures when each SBC speaker's audio leaves over the air and how far that is from its schedule. Needs Playout sync `measure` or `loop` and `CAP_NET_RAW`; in `measure` playback is unchanged, in `loop` it also corrects the speaker once per stream start. Takes effect after a bridge restart. Default `false`. See [Air sensor](/sendspin-bt-bridge/bluetooth-speakers/#air-sensor-experimental) |
| `DUPLICATE_DEVICE_CHECK` | boolean | Cross-bridge duplicate device detection |
| `AUTH_ENABLED` | boolean | Enable local web auth outside HA addon mode; HA addon mode always enforces auth |
| `SESSION_TIMEOUT_HOURS` | integer | Browser session lifetime |
| `BRUTE_FORCE_PROTECTION` | boolean | Enable temporary lockout after failed sign-ins |
| `BRUTE_FORCE_MAX_ATTEMPTS` | integer | Maximum failed attempts within the window |
| `BRUTE_FORCE_WINDOW_MINUTES` | integer | Rolling window for failed attempts |
| `BRUTE_FORCE_LOCKOUT_MINUTES` | integer | Lockout duration |
| `MA_API_URL` | string | Music Assistant REST URL |
| `MA_API_TOKEN` | string | Music Assistant API token |
| `MA_USERNAME` | string | Username last used for a successful MA connection flow |
| `MA_AUTO_SILENT_AUTH` | boolean | Allow addon/Ingress pages to try silent HA-backed MA token creation on open |
| `MA_ADDON_SLUG` | string | Slug of a Music Assistant add-on from a custom repository the bridge may sign in through (official and local add-ons need none) |
| `AI_ENABLED` | boolean | Experimental AI assistant, on for new installations |
| `MCP_ENABLED` | boolean | Experimental MCP server, on for new installations |
| `UPDATE_CHANNEL` | string | Update channel: `stable`, `rc`, or `beta` |
| `AUTO_UPDATE` | boolean | Allow bridge-managed auto-update where supported |
| `CHECK_UPDATES` | boolean | Enable update checks |
| `LOG_LEVEL` | string | Base log verbosity: `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `HA_AREA_NAME_ASSIST_ENABLED` | boolean | Auto-resolve Home Assistant area names for adapters |
| `STARTUP_BANNER_GRACE_SECONDS` | integer | Seconds before the startup banner appears (0–300) |
| `RECOVERY_BANNER_GRACE_SECONDS` | integer | Seconds before recovery/error banners appear (0–300) |
| `TRUSTED_PROXIES` | array | Extra proxy IPs allowed to supply trusted Ingress headers |

### Auto-managed keys

The following keys are written by the bridge at runtime and should not normally be edited by hand:

| Key | Type | Description |
|---|---|---|
| `CONFIG_SCHEMA_VERSION` | integer | Internal schema version for config migrations |
| `AUTH_PASSWORD_HASH` | string | PBKDF2-SHA256 hash of the web UI password |
| `SECRET_KEY` | string | Session signing key |
| `MA_AUTH_PROVIDER` | string | Auth provider used for the current MA connection (`"ha"`, etc.) |
| `MA_TOKEN_INSTANCE_HOSTNAME` | string | Hostname of the MA instance that issued the token |
| `MA_TOKEN_LABEL` | string | Human-readable label for the stored MA token |
| `MA_ACCESS_TOKEN` | string | Current MA OAuth access token |
| `MA_REFRESH_TOKEN` | string | MA OAuth refresh token for automatic renewal |
| `HA_ADAPTER_AREA_MAP` | object | Adapter MAC → Home Assistant area mapping |

> **Sensitive fields:** `AUTH_PASSWORD_HASH`, `SECRET_KEY`, `MA_ACCESS_TOKEN`, and `MA_REFRESH_TOKEN` are stripped from config downloads. **Upload** preserves the server-side values for these keys.

## Environment variables

The bridge reads environment variables at startup. They fall into three groups: **bootstrap** variables you may set yourself, **container internals** set by `entrypoint.sh`, and **Home Assistant addon** variables injected by the Supervisor.

### Bootstrap variables

These are the most commonly used overrides. `CONFIG_DIR` always determines where `config.json` lives, and `WEB_PORT` / `BASE_LISTEN_PORT` environment values are resolved before stored config values.

| Variable | Default | Description |
|---|---|---|
| `CONFIG_DIR` | `/config` | Config directory path |
| `WEB_PORT` | `8080` (standalone) | Direct web UI port override for Docker / LXC / systemd. **Ignored in HA addon mode** — Supervisor assigns the ingress port dynamically and the bridge does not open a parallel direct listener. |
| `BASE_LISTEN_PORT` | `8928` (standalone) | Starting port for auto-assigned player listeners. In HA addon mode the per-channel defaults are stable `8928`, rc `9028`, beta `9128` (so multiple addon variants do not clash). |
| `TZ` | from config | Timezone override applied when the runtime initializes local time handling |
| `BRIDGE_NAME` | from config | Optional bridge-name override before a stored name exists |
| `LOG_LEVEL` | `INFO` | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. Also settable via config or web UI |
| `DEMO_MODE` | *(unset)* | Set to `1`, `true`, or `yes` to run in demo/simulation mode without real Bluetooth hardware |
| `SENDSPIN_NAME` | `Sendspin-{hostname}` | Override the default player name prefix |
| `SENDSPIN_STATIC_DELAY_MS` | `0` | Global static audio delay override in milliseconds (0–5 000). Values outside the range are clamped; legacy negative defaults are no longer accepted by sendspin 7.0+. |

### Container internals

Set automatically by `entrypoint.sh` during container startup. Rarely need manual adjustment.

| Variable | Default | Description |
|---|---|---|
| `PULSE_SERVER` | *(auto-detected)* | PulseAudio / PipeWire socket path (e.g. `unix:/run/audio/pulse.sock`) |
| `PULSE_LATENCY_MSEC` | from config (`600`) | PulseAudio latency hint in milliseconds; set from `PULSE_LATENCY_MSEC` config key |
| `SENDSPIN_COMPENSATE_OUTPUT_LATENCY` | from config (`1`) | `0` turns the output latency compensation off, whatever `COMPENSATE_OUTPUT_LATENCY` says |
| `SENDSPIN_PLAYOUT_DIAG` | from config (`0`) | `1` turns the playback clock diagnostics on, whatever `PLAYOUT_DIAG` says |
| `AUDIO_UID` | `1000` | User ID for PulseAudio socket access |
| `AUDIO_GID` | *(from socket)* | Group ID for PulseAudio socket access |
| `DBUS_SYSTEM_BUS_ADDRESS` | *(auto-detected)* | D-Bus system bus socket path |
| `STARTUP_DEPENDENCY_WAIT_ATTEMPTS` | `45` | Maximum attempts to wait for D-Bus, Bluetooth, and audio during startup |
| `STARTUP_DEPENDENCY_WAIT_DELAY_SECONDS` | `1` | Delay in seconds between startup dependency checks |

Per-device sink routing is not an environment-variable contract: the daemon passes the discovered sink directly to GStreamer's `pulsesink device` property.

### Home Assistant addon variables

Injected by the HA Supervisor; read-only from the bridge's perspective.

| Variable | Default | Description |
|---|---|---|
| `SUPERVISOR_TOKEN` | *(HA only)* | Home Assistant Supervisor API token; its presence enables addon mode |
| `HA_CORE_URL` | `http://homeassistant:8123` | Home Assistant Core URL used for auth flows and API calls |
| `HOSTNAME` | *(system)* | Container hostname; used for addon-type detection |
| `SENDSPIN_HA_OPTIONS_FILE` | `/data/options.json` | Path to the addon options file written by the Supervisor |
| `SENDSPIN_HA_CONFIG_FILE` | `/data/config.json` | Path to the translated config file used in addon mode |
