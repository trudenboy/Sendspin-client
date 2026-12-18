---
title: Devices
description: Add speakers, local outputs and audio sources, then check the signal path.
---

**Outputs** play music from Music Assistant. **Sources** feed music into it. You can use the same bridge for both.

![Devices / Устройства](/sendspin-bt-bridge/screenshots/v3/en-devices.png)

## Add a Bluetooth speaker

1. Put the speaker in pairing mode. Disconnect any phone that automatically takes it over.
2. Open **Devices → Add device → Speaker**. Select the Bluetooth adapter closest to the speaker and press **Search**.
3. Select the device, confirm pairing and give the player a distinct name. Check the adapter and room before adding it.
4. Enable the Sendspin provider in Music Assistant. Start a track on the new player and check volume, pause and resume. If pairing is required, follow the PIN prompt. Local pairing can happen automatically on a shared Home Assistant host.

![Bluetooth / A2DP](/sendspin-bt-bridge/screenshots/v3/en-add.png)

Already paired? Check **Hardware → Bluetooth** before scanning again. A paired device still needs a player. For a USB DAC, sound card or HDMI select [Audio output](/sendspin-bt-bridge/audio-outputs/).

## Send audio from a phone or local input

1. Enable **Settings → Audio source**. This feature is experimental. In **Devices → Add source**, choose **Bluetooth source** or **Local input**.
2. For Bluetooth, press **Pair a device** and select the bridge on your phone within two minutes. For a local input, select the capture device on the bridge host.
3. Complete source pairing with Music Assistant when prompted. Select the active input and a compatible destination player or group. Send audio, check the input meter and start playback in Music Assistant.

![Audio source / Источник звука](/sendspin-bt-bridge/screenshots/v3/en-source.png)

If the meter moves but the room is silent, check source pairing, destination and mute on the receiving player. Adjust gain at the input and listening volume at the output. A headset microphone needs the hands-free profile. A2DP playback on that headset pauses during capture.

## Temporarily free a speaker

- **Release** lets a phone use the speaker. **Reclaim** resumes management. After repeated failures the bridge can release a speaker automatically. Check power and range before reclaiming it.
- **Standby** drops the Bluetooth connection. Wake the speaker manually or use wake-on-play where available. You can also start in standby. **Power save** keeps Bluetooth connected while suspending audio.
- **Disable** keeps settings but stops the player. Read the confirmation before removing a device or forgetting its Bluetooth pairing.

For an audible echo, use [group timing](/sendspin-bt-bridge/group-sync-tuning/). If the card shows an unavailable audio output, inspect [Hardware](/sendspin-bt-bridge/hardware/).
