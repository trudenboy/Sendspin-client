# Sendspin Bridge web interface

Vue 3, TypeScript, Pinia and Vue Router consume the bridge's FastAPI v1 service. Run the following from the repository root with Python 3.13+, uv and Node.js 22.12+.

## Local preview

```bash
uv sync --frozen --extra dev
(cd ui && npm ci && npm run build)
CONFIG_DIR="$(mktemp -d)" WEB_HOST=127.0.0.1 DEMO_MODE=true uv run --frozen python -m sendspin_bridge
```

Open http://127.0.0.1:8080/ for the production build. Keep one demo running. For hot reload, start `npm run dev` in `ui/` in a second terminal. Vite proxies `/api` to the local backend. Use the production build for [documentation screenshots](../docs-site/src/assets/SCREENSHOTS_TO_RETAKE.md).

## Where to change things

- `src/router/` and `src/views/` define Devices, Groups, Settings, Diagnostics and Hardware.
- `src/api/client.ts` handles the Ingress prefix and sessions. `src/composables/useEventStream.ts` subscribes to live events.
- `openapi.json` is exported from the Python API. Run `uv run python scripts/export_openapi.py` from the repository root after API changes, then `npm run gen:api` in `ui/`. Review generated types and settings metadata together.
- `src/i18n/locales/` contains language resources. Test English, Russian, a fallback locale and a right-to-left locale after changing layout.

## Checks

```bash
cd ui
npm run check:api
npm run check:locales
npm test
npm run build
```

The production build checks locale chunks. See [CONTRIBUTING.md](../CONTRIBUTING.md) for hardware checks.
