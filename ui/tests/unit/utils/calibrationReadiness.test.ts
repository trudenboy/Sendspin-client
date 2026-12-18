import { describe, it, expect } from 'vitest'
import { evaluateCalibrationReadiness } from '@/utils/calibrationReadiness'
import { makeDevice } from '../../fixtures/device'

describe('evaluateCalibrationReadiness', () => {
  it('returns success when Bluetooth speaker is connected, unmuted, and stable', () => {
    const dev = makeDevice({
      bluetooth: { connected: true, standby: false, rssi_dbm: -55, codec_name: 'sbc', adapter: { hci: 'hci0', mac: '00:11', name: 'hci0' } },
      audio: { has_sink: true, sink_missing: false, muted: false, sink_muted: false, volume: 65 },
      timing: { a2dp_prewarm_state: 'ready', pa_latency_ms: 800, reanchor_count_session: 0, playout: { mode: 'loop', settling: false, underruns: 0 } },
    })

    const res = evaluateCalibrationReadiness(dev)
    expect(res.tone).toBe('success')
    expect(res.ready).toBe(true)
    expect(res.issues).toEqual([])
    expect(res.facts).toEqual({
      codec: 'SBC',
      adapter: 'hci0',
      rssiDbm: -55,
      paLatencyMs: 800,
      prewarmState: 'ready',
    })
  })

  it('flags error issues for disconnected, standby, missing sink, and muted/zero volume', () => {
    const dev = makeDevice({
      bluetooth: { connected: false, standby: true },
      audio: { has_sink: false, muted: true, volume: 0 },
    })

    const res = evaluateCalibrationReadiness(dev)
    expect(res.tone).toBe('error')
    expect(res.ready).toBe(false)
    expect(res.issues.map((i) => i.code)).toEqual(['standby', 'no_sink', 'silent'])
  })

  it('flags warning issues for warming, settling, weak signal, and unstable stream', () => {
    const dev = makeDevice({
      bluetooth: { connected: true, standby: false, rssi_dbm: -82 },
      audio: { has_sink: true, muted: false, volume: 50 },
      timing: {
        a2dp_prewarm_state: 'warming',
        pa_latency_ms: 0,
        reanchor_count_session: 2,
        playout: { mode: 'measure', settling: true, underruns: 1 },
      },
    })

    const res = evaluateCalibrationReadiness(dev)
    expect(res.tone).toBe('warning')
    expect(res.ready).toBe(true)
    expect(res.issues.map((i) => i.code)).toEqual(['weak_signal', 'warming', 'settling', 'unstable_stream'])
  })
})
