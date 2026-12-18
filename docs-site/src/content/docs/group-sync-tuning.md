---
title: Group sync tuning
description: Calibrate in Music Assistant and fine-tune Bluetooth delays while listening.
---

## Start with the group

Sign in under **Settings → Music Assistant**. Create or select a sync group in Music Assistant. In **Groups**, refresh the list and check that the intended speakers are members. Start the same track on the group.

![Groups / Группы](/sendspin-bt-bridge/screenshots/v3/en-groups.png)

## Calibrate in Music Assistant

1. Open a speaker's **Timing** tab. Confirm the Bluetooth connection, check the adapter and codec, unmute the speaker and set a comfortable audible volume. Follow any readiness warning.
2. Choose **Calibrate in Music Assistant** or go to **Music Assistant → Settings → Sendspin Sync**. Follow the measurement or room correction instructions there.
3. The bridge silently prepares the A2DP path. Wait until it is ready. Automatic sync corrections and manual delay edits pause while Music Assistant measures. Replay the same passage after measurement.

![Timing / Тайминг](/sendspin-bt-bridge/screenshots/v3/en-timing.png)

## Tune by ear

Choose **Groups → Tune by ear**. Play a track with a clear beat. Keep one player as a reference, mute the others and bring them back one at a time.

![Tune by ear / Настройка на слух](/sendspin-bt-bridge/screenshots/v3/en-tune.png)

- If a speaker sounds **late**, press **+**. Increasing compensation sends the audio earlier. If it sounds **early**, press **−**.
- Try 10 ms, then 5 ms. Open **Timing** for 1 ms adjustments in the ±250 ms window. Undo a change if the echo gets worse. Check the full group again.
- Profiles depend on the adapter, codec and sample rate. If a warning appears after reconnecting, check which path changed before adjusting again. Reset saved profiles only if you plan to retune.

## What each measurement covers

```mermaid
flowchart TB
  A["Music Assistant schedule"] --> B["Host output clock"]
  B --> C["A2DP transmission"]
  C --> D["Speaker processing"]
  D --> E["Sound in the room"]
  B -.-> F["Playout measurement"]
  C -.-> G["SBC air sensor"]
  E -.-> H["Music Assistant calibration"]
```

If two speakers have the same measured transport delay, their internal processing can still differ. Compare the sound at your normal listening position.

## When timing changes between tracks

Check the output and Bluetooth signal first. A warm hold keeps the output open after stopping. The optional **Settings → Bridge sync** controls are for investigating transport timing. Start with measurement. The [SBC air sensor](/sendspin-bt-bridge/bluetooth-speakers/) cannot measure the sound at your listening position.
