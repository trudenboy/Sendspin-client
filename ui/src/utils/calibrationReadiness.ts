import type { Device } from '@/api/types'

export type ReadinessIssueCode =
  | 'disconnected'
  | 'standby'
  | 'no_sink'
  | 'silent'
  | 'warming'
  | 'settling'
  | 'weak_signal'
  | 'unstable_stream'

export interface ReadinessIssue {
  code: ReadinessIssueCode
  severity: 'error' | 'warning'
  params?: Record<string, string | number>
}

export interface CalibrationReadiness {
  tone: 'success' | 'warning' | 'error'
  ready: boolean
  issues: ReadinessIssue[]
  facts: {
    codec: string | null
    adapter: string | null
    rssiDbm: number | null
    paLatencyMs: number | null
    prewarmState: string
  }
}

export function evaluateCalibrationReadiness(device: Device): CalibrationReadiness {
  const issues: ReadinessIssue[] = []
  const bt = device.bluetooth
  const playout = device.timing.playout
  const paLatencyMs = device.timing.pa_latency_ms ?? playout?.pa_latency_ms ?? null
  const prewarmState = device.timing.a2dp_prewarm_state ?? 'idle'

  if (bt) {
    if (bt.standby) {
      issues.push({ code: 'standby', severity: 'error' })
    } else if (!bt.connected) {
      issues.push({ code: 'disconnected', severity: 'error' })
    }
    if (bt.rssi_dbm != null && bt.rssi_dbm < -75) {
      issues.push({ code: 'weak_signal', severity: 'warning', params: { dbm: bt.rssi_dbm } })
    }
  }

  if (!device.audio.has_sink || device.audio.sink_missing) {
    issues.push({ code: 'no_sink', severity: 'error' })
  }

  if (device.audio.muted || device.audio.sink_muted || device.audio.volume <= 0) {
    issues.push({ code: 'silent', severity: 'error' })
  }

  if (prewarmState === 'warming') {
    issues.push({ code: 'warming', severity: 'warning' })
  }

  if (playout && playout.mode !== 'off' && playout.settling) {
    issues.push({ code: 'settling', severity: 'warning' })
  }

  if ((playout?.underruns ?? 0) > 0 || (device.timing.reanchor_count_session ?? 0) > 0 || paLatencyMs === 0) {
    issues.push({ code: 'unstable_stream', severity: 'warning' })
  }

  const hasError = issues.some((i) => i.severity === 'error')
  const hasWarning = issues.some((i) => i.severity === 'warning')
  const tone: CalibrationReadiness['tone'] = hasError ? 'error' : hasWarning ? 'warning' : 'success'

  return {
    tone,
    ready: !hasError,
    issues,
    facts: {
      codec: bt?.codec_name ? bt.codec_name.toUpperCase() : null,
      adapter: bt ? bt.adapter?.name || bt.adapter?.hci || bt.adapter?.mac || null : null,
      rssiDbm: bt?.rssi_dbm ?? null,
      paLatencyMs: paLatencyMs != null ? Math.round(paLatencyMs) : null,
      prewarmState,
    },
  }
}
