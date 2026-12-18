# Documentation screenshots

Use the [local demo](../../../ui/README.md) built from the same revision as the docs. Capture at 1440 × 960 with a light theme, reduced motion and default zoom. Set the UI language in Preferences. Keep the DEMO badge visible. Use a documentation hostname and address such as `audio-bridge` and `192.0.2.10` in the demo responses. Suppress simulated update notices in the demo data. Check each capture for host details and credentials.

Save both `en-` and `ru-` PNGs in `docs-site/public/screenshots/v3/`.

| Basename | Capture |
|---|---|
| devices | Devices, compact view with active and disconnected players |
| add, output, source | Add device, then each of the three tabs |
| timing | Living Room → Timing |
| groups, tune | Groups, then Main Floor → Tune by ear |
| hardware, audio | Hardware → Bluetooth and Audio |
| settings, mcp | Settings → General and MCP & AI agents |
| diagnostics, help | Diagnostics → Overview and Troubleshoot |

Keep older assets used by historical pages. Demo mode cannot verify login, Ingress, actual audio or Bluetooth behaviour. For those tasks use an authorized test instance.

Run `npm ci && npm run build` in `docs-site/`, then `npm run preview`. Review both language versions under `/sendspin-bt-bridge/` and `/sendspin-bt-bridge/ru/`. Check links, image loading, diagram rendering and phone layouts.
