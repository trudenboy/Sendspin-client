# Sendspin Bluetooth Bridge (Beta)

![Supports aarch64 Architecture][aarch64-shield]
![Supports amd64 Architecture][amd64-shield]
![Stable supports armv7][armv7-shield]

Bridge Music Assistant's Sendspin protocol to Bluetooth speakers.
Stream audio from Music Assistant to any Bluetooth A2DP speaker
connected to your Home Assistant host.

## About

![Beta channel notice](https://img.shields.io/badge/Beta%20channel-Experimental-ef4444?style=for-the-badge&labelColor=991b1b&color=ef4444)

**Beta channel notice:** This Home Assistant addon variant tracks the `beta` image lane. Install this variant from the store to receive Beta builds; the bridge UI only indicates the installed track, while switching tracks still happens in the Home Assistant store.

Open the add-on through Home Assistant Ingress. In **Settings → Music Assistant**, connect your server. Choose **Devices → Add device** to pair a speaker or select a local USB DAC, HDMI output or sound card exposed by Home Assistant.

- Create a separate Music Assistant player for each output.
- Calibrate in Music Assistant and adjust group timing by ear.
- Enable the experimental audio source to stream from a phone or local input.
- Inspect Bluetooth and audio hardware, release a speaker or run guided diagnostics. AI and MCP are optional and disabled by default.

## Documentation

For full documentation, see [DOCS.md](DOCS.md) or visit the
[documentation site](https://trudenboy.github.io/sendspin-bt-bridge).

## Update channels

- Stable images support AMD64, ARM64 and ARMv7. RC and beta images are built for AMD64 and ARM64.
- The installed addon track is determined by the addon variant you install from the Home Assistant store.
- The bridge UI only indicates the current track and update guidance; it does not switch the installed addon track.
- When RC or Beta addon variants are published, switching tracks means installing the matching addon variant from the Home Assistant store.
- Stable / RC / Beta addon variants use different default HA ingress ports and different default player listen-port ranges, so they can run side by side on one HAOS host.
- Stable starts automatically after host boot; RC and Beta default to manual start so prerelease tracks stay opt-in.
- Supervisor selects a free Ingress port for each installation. Open the add-on from the sidebar.
- In addon mode, auth is always enforced by Home Assistant / Ingress; the standalone password toggle does not apply here.
- Silent Home Assistant token bootstrap for Music Assistant only works through the addon/Ingress flow, so related UI helpers are intentionally addon-scoped.
- Do **not** configure the same Bluetooth speaker in more than one addon variant at the same time.

[aarch64-shield]: https://img.shields.io/badge/aarch64-yes-green.svg
[amd64-shield]: https://img.shields.io/badge/amd64-yes-green.svg
[armv7-shield]: https://img.shields.io/badge/armv7-stable-green.svg
