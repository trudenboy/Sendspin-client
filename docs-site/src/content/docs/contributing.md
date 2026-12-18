---
title: Development & Contributing
description: Developer guide for Sendspin Bluetooth Bridge
---

## Local development

From the repository root, use Python 3.13+, uv and Node.js 22.12+ with npm. Build the UI before starting the demo on a free port 8080.

```bash
uv sync --frozen --extra dev
(cd ui && npm ci && npm run build)
CONFIG_DIR="$(mktemp -d)" WEB_HOST=127.0.0.1 DEMO_MODE=true uv run --frozen python -m sendspin_bridge
```

Open `http://127.0.0.1:8080/`. Review the [process diagram](/sendspin-bt-bridge/architecture/) and [API](/sendspin-bt-bridge/api/). Demo data exercises the interface. Use real devices for pairing, audio and button tests.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy --config-file pyproject.toml src/sendspin_bridge/
uv run python -m pytest tests/ -q
(cd ui && npm run check:api && npm run check:locales && npm test)
(cd docs-site && npm ci && npm run build)
```

### Manual Test Checklist

Use this checklist when making changes:

- [ ] Container starts without errors (`docker logs -f sendspin-client`)
- [ ] Web UI loads at `http://localhost:8080`
- [ ] Bluetooth device connects and appears in the web UI
- [ ] Music Assistant detects the player
- [ ] Audio plays through the Bluetooth speaker
- [ ] Volume slider changes speaker volume
- [ ] Auto-reconnect triggers after disconnecting (~10 s)
- [ ] Config changes persist after container restart
- [ ] `/api/v1/status` returns valid JSON

## Branching Strategy

- `main` — canonical latest stable release (`X.Y.Z`) and Home Assistant add-on repository storefront (`ha-addon/`, `ha-addon-rc/`, `ha-addon-beta/`)
- `bugfix` — bugfixes and security patches (`X.Y.(Z+1)`) for the active stable minor line, merged into `main` to cut a patch release
- `rc` — v3 release candidates (`X.Y.Z-rc.N`) targeting stable Music Assistant `2.11.x`
- `beta` — experimental and new features (`X.Y.Z-beta.N`) tracking Music Assistant `beta`/`dev`
- Topic branches — branch off the target lane (`bugfix`, `rc`, or `beta`) as `fix/<description>` or `feat/<description>` and submit a PR against that branch

## Reporting a Bug

Open an [issue on GitHub](https://github.com/trudenboy/sendspin-bt-bridge/issues). Include:
- Deployment method (Docker / HA Addon / Proxmox LXC)
- Log output
- Host OS, audio system (PipeWire/PulseAudio), Bluetooth adapter model
- Steps to reproduce

## CI/CD

Updating `VERSION` on `main` (`X.Y.Z`, including patch releases merged from `bugfix`), `rc` (`X.Y.Z-rc.N`), or `beta` (`X.Y.Z-beta.N`) automatically:
1. Enforces branch-to-channel rules, runs lint + pytest, and tags `v{version}`
2. Builds multi-platform Docker images (`linux/amd64`, `linux/arm64`, plus `linux/arm/v7` for stable) and pushes to `ghcr.io/trudenboy/sendspin-bt-bridge`
3. Syncs `ha-addon/`, `ha-addon-rc/`, and `ha-addon-beta/` on `main` and publishes the GitHub Release / prerelease tarball

## Attribution

This project grew out of [loryanstrant/Sendspin-client](https://github.com/loryanstrant/Sendspin-client). Thanks to the [Music Assistant](https://www.music-assistant.io/) team for the Sendspin protocol and CLI.

## Further reading

- [Architecture](/sendspin-bt-bridge/architecture/) — deep dive into the process model, IPC protocol, audio routing, Bluetooth state machine, MA integration, authentication, and graceful degradation
- [docs/history/v1-v2.0.md](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/docs/history/v1-v2.0.md) — narrative history of the project's evolution (v1 → v2, key design decisions)
- [CHANGELOG.md](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/CHANGELOG.md) — full version history
