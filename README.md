# [Sendspin](https://www.sendspin-audio.com/) Bluetooth Bridge

[![GitHub Release](https://img.shields.io/github/v/release/trudenboy/sendspin-bt-bridge?style=flat&logo=github)](https://github.com/trudenboy/sendspin-bt-bridge/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/trudenboy/sendspin-bt-bridge/ci.yml?branch=main&label=CI&logo=githubactions)](https://github.com/trudenboy/sendspin-bt-bridge/actions/workflows/ci.yml)
[![Docker Pulls](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fghcr-badge.elias.eu.org%2Fapi%2Ftrudenboy%2Fsendspin-bt-bridge%2Fsendspin-bt-bridge&query=downloadCount&label=Docker%20Pulls&logo=docker&color=blue)](https://github.com/trudenboy/sendspin-bt-bridge/pkgs/container/sendspin-bt-bridge)
[![HA Installs](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fanalytics.home-assistant.io%2Faddons.json&query=%24%5B%2285b1ecde_sendspin_bt_bridge%22%5D.total&label=HA%20Installs&logo=homeassistant&color=18bcf2)](https://analytics.home-assistant.io/apps/)
[![GitHub Stars](https://img.shields.io/github/stars/trudenboy/sendspin-bt-bridge?style=flat&logo=github)](https://github.com/trudenboy/sendspin-bt-bridge/stargazers)
[![License: MIT](https://img.shields.io/github/license/trudenboy/sendspin-bt-bridge?style=flat&color=9070B8)](LICENSE)
[![Try Demo](https://img.shields.io/badge/Try_Demo-Live-brightgreen?style=flat&logo=render)](https://sendspin-demo.onrender.com)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom_Repository-41BDF5?style=flat&logo=homeassistant)](https://hacs.xyz/)
[![Donate via WhyDonate](https://img.shields.io/badge/WhyDonate-Support-00a884?style=flat&logoColor=white)](https://whydonate.com/donate/sendspin-bluetooth-bridge)
[![Donate Crypto via NOWPayments](https://img.shields.io/badge/Crypto-NOWPayments-1976D2?style=flat&logo=bitcoin&logoColor=white)](https://nowpayments.io/donation/trudenboy)

**🏠 [Landing Page](https://sendspin-bt-bridge.pages.dev/)** · **📖 [Documentation](https://trudenboy.github.io/sendspin-bt-bridge/)** · **🚀 [Live Demo](https://sendspin-demo.onrender.com)** · **💜 [Sponsor](#sponsor-the-project)** · **RU [Русская версия](README.ru.md)**

[Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Play [Music Assistant](https://www.music-assistant.io/) on Bluetooth speakers, headphones, USB DACs and HDMI outputs. In the other direction, the experimental audio source sends sound from a phone or local input to Music Assistant for playback in a room or group.

![Devices in the bridge web interface](docs-site/public/screenshots/v3/en-devices.png)

## What you need

- Music Assistant 2.11 with the [Sendspin provider](https://www.music-assistant.io/player-support/sendspin/) enabled.
- A Linux host with PulseAudio or PipeWire. For Bluetooth use an adapter and an A2DP speaker or headset. For wired playback choose a local audio output.
- Python 3.13+ for native installations. The stable image supports AMD64, ARM64 and ARMv7.

### Tested on

| Platform | Hardware | Audio system |
|----------|----------|-------------|
| Home Assistant OS 17+ | Proxmox VM, Raspberry Pi 4/5 | PulseAudio 17 |
| Ubuntu 22.04 / 24.04 | x86_64, aarch64 | PulseAudio / PipeWire |
| Proxmox VE 8.x LXC | x86_64 | PulseAudio |
| OpenWrt 23+ LXC | aarch64, armv7 | PulseAudio |

## Try the interface

Use the [online demo](https://sendspin-demo.onrender.com) or run the [local demo](ui/README.md) with simulated players, groups and diagnostics. For real audio follow an installation guide below.

## Quick start: Home Assistant

The fastest path is the Home Assistant addon.

[![Add repository to HA](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Ftrudenboy%2Fsendspin-bt-bridge)

1. Add the repository to Home Assistant.
2. Install **Sendspin Bluetooth Bridge** from the Add-on Store.
3. Start the addon and open the web UI from the HA sidebar.
4. Open **Settings → Music Assistant**, sign in and choose **Devices → Add device**. Start a track on the new player.

Full Home Assistant guide: <https://trudenboy.github.io/sendspin-bt-bridge/installation/ha-addon/>

## Quick start: Docker

```bash
git clone https://github.com/trudenboy/sendspin-bt-bridge.git
cd sendspin-bt-bridge
docker compose up -d
```

Open `http://<host-ip>:8080/` and follow the onboarding checklist. Full Docker guide: <https://trudenboy.github.io/sendspin-bt-bridge/installation/docker/>

## Choose your deployment

| Deployment | Best for | Install path | Docs |
|---|---|---|---|
| **Home Assistant Addon** | HAOS / Supervised users | Add-on Store | [Open guide](https://trudenboy.github.io/sendspin-bt-bridge/installation/ha-addon/) |
| **Docker** | Generic Linux hosts | `docker compose up -d` | [Open guide](https://trudenboy.github.io/sendspin-bt-bridge/installation/docker/) |
| **Raspberry Pi** | Pi-based installs | Docker-based setup | [Open guide](https://trudenboy.github.io/sendspin-bt-bridge/installation/raspberry-pi/) |
| **Proxmox / OpenWrt LXC** | Appliances, routers, lightweight hosts | Host bootstrap script | [Open guide](https://trudenboy.github.io/sendspin-bt-bridge/installation/lxc/) |

## Playback and control

- [Devices](https://trudenboy.github.io/sendspin-bt-bridge/devices/) lists outputs and sources. Choose standby, warm hold or automatic disconnection per player. Use Release to let a phone connect to a speaker.
- [Hardware](https://trudenboy.github.io/sendspin-bt-bridge/hardware/) shows Bluetooth bonds, controller power, audio profiles, ports and input levels.
- [Groups](https://trudenboy.github.io/sendspin-bt-bridge/group-sync-tuning/) links to Music Assistant calibration. Fine-tune by ear during playback and save compensation by adapter, codec and sample rate.
- [Diagnostics](https://trudenboy.github.io/sendspin-bt-bridge/troubleshooting/) separates Bluetooth, the audio link and account sign-in. The guided checks work offline. New installations enable AI and MCP. Upgrades preserve your settings.

![Group tuning during playback](docs-site/public/screenshots/v3/en-tune.png)

## Upgrading from 2.x

Back up the configuration directory. Schema 6 migrates speakers to `players` and separates `PLAYER_STATE`. Use the bridge interface for player settings. Home Assistant add-on options cover startup only. See the [migration guide](https://trudenboy.github.io/sendspin-bt-bridge/configuration/).

## Architecture and automation

The Vue interface uses FastAPI under `/api/v1`. Read `/api/v1/status` for the dashboard snapshot and `/api/v1/events` for live SSE updates. Use the [API catalog](https://trudenboy.github.io/sendspin-bt-bridge/api/) to migrate automations. Each player runs in its own Sendspin process. The source client captures audio for Music Assistant to route. See the [process and audio diagrams](https://trudenboy.github.io/sendspin-bt-bridge/architecture/).

Stable and patch development use `main` and `bugfix`. `rc` and `beta` carry the next two release lines. [Project roadmap](ROADMAP.md).

## Documentation map

Use the docs site for the full guides and reference:

- [Installation](https://trudenboy.github.io/sendspin-bt-bridge/installation/ha-addon/)
- [Configuration](https://trudenboy.github.io/sendspin-bt-bridge/configuration/)
- [Web UI](https://trudenboy.github.io/sendspin-bt-bridge/web-ui/)
- [Devices](https://trudenboy.github.io/sendspin-bt-bridge/devices/)
- [API Reference](https://trudenboy.github.io/sendspin-bt-bridge/api/)
- [Troubleshooting](https://trudenboy.github.io/sendspin-bt-bridge/troubleshooting/)
- [Architecture](https://trudenboy.github.io/sendspin-bt-bridge/architecture/)
- [Test stand](https://trudenboy.github.io/sendspin-bt-bridge/test-stand/)

## Community and support

- [GitHub Issues](https://github.com/trudenboy/sendspin-bt-bridge/issues)
- [Music Assistant community discussion](https://github.com/orgs/music-assistant/discussions/5061)
- [Home Assistant community thread](https://community.home-assistant.io/t/sendspin-bluetooth-bridge-turn-any-bt-speaker-into-an-ma-player-and-ha/993762)
- [Discord channel](https://discord.com/channels/330944238910963714/1479933490991599836)

## Sponsor the project

[![Donate via WhyDonate](https://img.shields.io/badge/Donate-WhyDonate-00a884?style=for-the-badge&logoColor=white)](https://whydonate.com/donate/sendspin-bluetooth-bridge)
[![Donate Crypto via NOWPayments](https://img.shields.io/badge/Donate-Crypto-1976D2?style=for-the-badge&logo=bitcoin&logoColor=white)](https://nowpayments.io/donation/trudenboy)
[![Tip on Lightning](https://img.shields.io/badge/⚡-Tip_Sats-F7931A?style=for-the-badge&logoColor=white)](https://getalby.com/p/treepersistent936456)

If this bridge saves you time or fits your setup well, consider sponsoring development:

- 💚 [WhyDonate](https://whydonate.com/donate/sendspin-bluetooth-bridge) — one-time and recurring donations, cards / iDEAL / SEPA, donor picks the amount
- 💎 [Crypto via NOWPayments](https://nowpayments.io/donation/trudenboy) — one-click donation page, 70+ coins, no account required

### Direct crypto (zero fees, no intermediaries)

- ⚡ **Lightning:** `treepersistent936456@getalby.com`
- ₿ **BTC:** `bc1qkxj9fgc78288udyn7mu4d3m5t0mvw8qsj8zga8`
- 💵 **USDT (TRC20):** `TYX4TVFNkfJWhSVNLQiJK8o3Yafw8WxAgJ`
- 💵 **USDT / ETH (ERC20 / BSC / Polygon):** `0x1ed18de295f3448538d36204dbc156da038046e8`

The project is MIT-licensed and stays free regardless of donations — there is no premium tier or paywalled features. Filing a clear bug report or contributing a fix is just as valuable.

See the [full Sponsor page](https://trudenboy.github.io/sendspin-bt-bridge/support/) for the complete FAQ and additional payment networks.

## Project links

- [Contributing](CONTRIBUTING.md)
- [Roadmap](ROADMAP.md)
- [License (MIT)](LICENSE)
- [Changelog](CHANGELOG.md)
- [Security Policy](SECURITY.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [History](docs/history/v1-v2.0.md)
