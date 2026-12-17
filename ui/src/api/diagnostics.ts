import { api, apiUrl, unwrap } from './client'
import type { Job } from './types'

export function getDiagnostics() {
  return unwrap(api().GET('/api/v1/diagnostics'))
}

export function getRecoveryAssistant() {
  return unwrap(api().GET('/api/v1/diagnostics/recovery'))
}

export function getRecoveryTimeline() {
  return unwrap(api().GET('/api/v1/diagnostics/timeline'))
}

export function getOperatorGuidance() {
  return unwrap(api().GET('/api/v1/diagnostics/guidance'))
}

export function getOnboardingAssistant() {
  return unwrap(api().GET('/api/v1/diagnostics/onboarding'))
}

export function getPreflight() {
  return unwrap(api().GET('/api/v1/bridge/preflight'))
}

export interface LikelyCause {
  code: string
  title: string
  hint: string
  action_key: string
  confidence: 'high' | 'medium' | 'low' | string
}

export interface BugreportData {
  markdown_short: string
  text_full: string
  suggested_description: string
  likely_causes?: LikelyCause[]
  report: Record<string, unknown>
}

export interface TroubleshootTarget {
  kind: 'bridge' | 'device'
  device_id: string | null
  name: string
}

export interface TroubleshootFinding {
  code: string
  severity: 'info' | 'warning' | 'error'
  params: Record<string, unknown>
}

export interface TroubleshootAction {
  key: string
  label: string
  device_names?: string[]
  check_key?: string
}

export interface TroubleshootSettingChange {
  scope: 'bridge' | 'device'
  key: string
  label: string
  value_type: 'boolean' | 'integer' | 'enum'
  current: boolean | number | string
  proposed: boolean | number | string
  requires_restart: boolean
  reason?: string
}

export interface TroubleshootSymptom {
  id: 'dropouts' | 'out_of_sync' | 'silent' | 'disconnects' | 'not_found' | 'volume'
  findings: TroubleshootFinding[]
  actions: TroubleshootAction[]
  suggested_changes: TroubleshootSettingChange[]
  has_automated_fixes: boolean
}

export interface HaAiEntity {
  entity_id: string
  name: string
}

export interface TroubleshootAiAvailability {
  ha_available: boolean
  ha_entities: HaAiEntity[]
  reason: string
}

export interface TroubleshootContext {
  target: TroubleshootTarget
  symptoms: TroubleshootSymptom[]
  active_issues_count: number
  ai: TroubleshootAiAvailability
}

export interface TroubleshootPromptResult {
  prompt: string
  char_count: number
  redacted_count: number
}

export interface TroubleshootApplyResult {
  applied: { scope: string; key: string; value: unknown }[]
  restart_needed: boolean
}

export interface AiTroubleshootResult {
  entity_id: string
  entity_name: string
  description: string
  answer: string
  analysis: string
  suggestions: TroubleshootSettingChange[]
  skipped_suggestions_count: number
  parse_fallback: boolean
}

export function startAiTroubleshoot(body: {
  description: string
  device_id?: string | null
  entity_id?: string | null
}) {
  return unwrap(
    api().POST('/api/v1/diagnostics/troubleshoot/ai', {
      body: {
        description: body.description,
        device_id: body.device_id ?? null,
        entity_id: body.entity_id ?? null,
      },
    }),
  ) as Promise<Job>
}

export async function getTroubleshootContext(deviceId?: string | null) {
  return (await unwrap(
    api().GET('/api/v1/diagnostics/troubleshoot', {
      params: deviceId ? { query: { device_id: deviceId } } : undefined,
    }),
  )) as unknown as TroubleshootContext
}

export async function buildTroubleshootPrompt(description: string, deviceId?: string | null) {
  return (await unwrap(
    api().POST('/api/v1/diagnostics/troubleshoot/prompt', {
      body: { description, device_id: deviceId ?? null },
    }),
  )) as unknown as TroubleshootPromptResult
}

export async function applyTroubleshootChanges(
  changes: { scope: 'bridge' | 'device'; key: string; value: boolean | number | string }[],
  deviceId?: string | null,
) {
  return (await unwrap(
    api().POST('/api/v1/diagnostics/troubleshoot/apply', {
      body: { device_id: deviceId ?? null, changes },
    }),
  )) as unknown as TroubleshootApplyResult
}

export async function getBugreport() {
  return (await unwrap(api().GET('/api/v1/diagnostics/bug-report'))) as unknown as BugreportData
}

export function checkProxyAvailable() {
  return unwrap(api().GET('/api/v1/diagnostics/bug-report/proxy'))
}

export function submitBugreport(data: { title: string; description: string; email: string; diagnostics_text?: string }) {
  return unwrap(api().POST('/api/v1/diagnostics/bug-report', { body: data }))
}

export function rerunCheck(checkKey: string, deviceNames?: string[]) {
  return unwrap(
    api().POST('/api/v1/diagnostics/checks/{check_key}/run', {
      params: { path: { check_key: checkKey } },
      body: { device_names: deviceNames ?? null },
    }),
  )
}

export function downloadBugreport() {
  window.location.href = apiUrl('/api/v1/diagnostics/report')
}

export function downloadTimelineCsv() {
  window.location.href = apiUrl('/api/v1/diagnostics/timeline.csv')
}

export interface LogsResponse {
  logs: string[]
  runtime: string
  has_recent_issues: boolean
  recent_issue_count: number
  recent_issue_level: string
}

export async function getLogs(lines = 200) {
  return (await unwrap(api().GET('/api/v1/diagnostics/logs', { params: { query: { lines } } }))) as unknown as LogsResponse
}

export function downloadLogs() {
  window.location.href = apiUrl('/api/v1/diagnostics/logs.txt')
}

export interface McpDiscoveryState {
  announced: boolean
  uuid: string | null
  url: string | null
  reason: string
  last_error: string | null
}

export interface McpStatus {
  enabled: boolean
  endpoint: string
  port: number
  direct_url: string
  internal_url: string | null
  is_ha_addon: boolean
  ingress_port_dynamic: boolean
  auth_required: boolean
  ha_discovery_profile: 'read_only' | 'control' | 'troubleshoot'
  ha_discovery: McpDiscoveryState
  profiles: ('read_only' | 'control' | 'troubleshoot')[]
  tool_counts: Record<string, number>
  active_tokens_count: number
}

export function getMcpStatus(): Promise<McpStatus> {
  return unwrap(api().GET('/api/v1/diagnostics/mcp')) as unknown as Promise<McpStatus>
}

export { setLogLevel } from './status'
