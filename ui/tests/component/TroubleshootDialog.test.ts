import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import TroubleshootDialog from '@/components/diagnostics/TroubleshootDialog.vue'
import en from '@/i18n/locales/en.json'

const diagApi = vi.hoisted(() => ({
  getTroubleshootContext: vi.fn(),
  buildTroubleshootPrompt: vi.fn(),
  applyTroubleshootChanges: vi.fn(),
  startAiTroubleshoot: vi.fn(),
}))
const runGuidance = vi.hoisted(() => vi.fn())
const copyMock = vi.hoisted(() => vi.fn().mockResolvedValue(true))
const refreshMock = vi.hoisted(() => vi.fn().mockResolvedValue(undefined))
const waitForJob = vi.hoisted(() => vi.fn())

vi.mock('@/api/diagnostics', () => diagApi)
vi.mock('@/composables/useGuidanceActions', () => ({
  useGuidanceActions: () => ({ run: runGuidance }),
}))
vi.mock('@/utils/clipboard', () => ({
  copyToClipboard: copyMock,
}))
vi.mock('@/stores/bridge', () => ({
  useBridgeStore: () => ({ devices: [], refresh: refreshMock }),
}))
vi.mock('@/stores/jobs', () => ({
  useJobsStore: () => ({ waitFor: waitForJob }),
}))

async function openDialog(props: Record<string, unknown> = {}) {
  setActivePinia(createPinia())
  const w = mount(TroubleshootDialog, {
    props: { modelValue: false, ...props },
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })],
      stubs: { Teleport: true },
    },
  })
  await w.setProps({ modelValue: true })
  await flushPromises()
  return w
}

function baseContext(aiOverrides: Record<string, unknown> = {}) {
  return {
    target: { kind: 'device', device_id: 'spk-1', name: 'Kitchen JBL' },
    active_issues_count: 1,
    ai: { ha_available: false, ha_entities: [], reason: 'not_configured', ...aiOverrides },
    symptoms: [
      {
        id: 'dropouts',
        has_automated_fixes: true,
        findings: [{ code: 'weak_rssi', severity: 'warning', params: { rssi_dbm: -80 } }],
        actions: [],
        suggested_changes: [
          {
            scope: 'device',
            key: 'prefer_sbc',
            label: 'Prefer SBC codec (speaker)',
            value_type: 'boolean',
            current: false,
            proposed: true,
            requires_restart: false,
            reason: 'Stabilize link',
          },
        ],
      },
      { id: 'out_of_sync', has_automated_fixes: false, findings: [], actions: [], suggested_changes: [] },
      { id: 'silent', has_automated_fixes: false, findings: [], actions: [], suggested_changes: [] },
      { id: 'disconnects', has_automated_fixes: false, findings: [], actions: [], suggested_changes: [] },
      { id: 'not_found', has_automated_fixes: false, findings: [], actions: [], suggested_changes: [] },
      { id: 'volume', has_automated_fixes: false, findings: [], actions: [], suggested_changes: [] },
    ],
  }
}

describe('TroubleshootDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    diagApi.getTroubleshootContext.mockResolvedValue(baseContext())
    diagApi.applyTroubleshootChanges.mockResolvedValue({
      applied: [{ scope: 'device', key: 'prefer_sbc', value: true }],
      restart_needed: false,
    })
    diagApi.buildTroubleshootPrompt.mockResolvedValue({ prompt: 'SANITIZED PROMPT', char_count: 16, redacted_count: 2 })
  })

  it('loads symptoms, opens dropouts fix, applies selected setting, and escalates to bug report', async () => {
    const w = await openDialog({ deviceId: 'spk-1' })
    expect(diagApi.getTroubleshootContext).toHaveBeenCalledWith('spk-1')

    await w.get('[data-symptom="dropouts"]').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('-80 dBm')
    expect(w.text()).toContain('Prefer SBC codec (speaker)')

    await w.get('[data-apply-troubleshoot]').trigger('click')
    await flushPromises()
    expect(diagApi.applyTroubleshootChanges).toHaveBeenCalledWith(
      [{ scope: 'device', key: 'prefer_sbc', value: true }],
      'spk-1',
    )

    await w.get('[data-escalate-bugreport]').trigger('click')
    expect(w.emitted('report')).toBeTruthy()
    expect(w.emitted('report')![0]![0]).toMatchObject({
      troubleshootSummary: expect.stringContaining('Kitchen JBL'),
    })
  })

  it('builds and copies a sanitized prompt when HA AI is unavailable', async () => {
    const w = await openDialog({ deviceId: 'spk-1' })
    await w.get('[data-troubleshoot-prompt-card]').trigger('click')
    await flushPromises()
    await w.find('#troubleshoot-description').setValue('Crackles every 15 seconds')
    await w.get('[data-copy-prompt]').trigger('click')
    await flushPromises()
    expect(diagApi.buildTroubleshootPrompt).toHaveBeenCalledWith('Crackles every 15 seconds', 'spk-1')
    expect(copyMock).toHaveBeenCalledWith('SANITIZED PROMPT')
    expect(w.find('[data-prompt-copied]').exists()).toBe(true)
  })

  it('runs Home Assistant AI job, lets user apply validated suggestion, and escalates with aiAnalysis', async () => {
    diagApi.getTroubleshootContext.mockResolvedValue(
      baseContext({
        ha_available: true,
        reason: 'ok',
        ha_entities: [
          { entity_id: 'ai_task.ollama', name: 'Local Ollama' },
          { entity_id: 'ai_task.openai', name: 'OpenAI' },
        ],
      }),
    )
    diagApi.startAiTroubleshoot.mockResolvedValue({
      id: 'job-1',
      kind: 'diagnostics.ai_troubleshoot',
      status: 'running',
      created_at: '',
      updated_at: '',
      progress: {},
    })
    waitForJob.mockResolvedValue({
      id: 'job-1',
      kind: 'diagnostics.ai_troubleshoot',
      status: 'succeeded',
      created_at: '',
      updated_at: '',
      progress: {},
      result: {
        entity_id: 'ai_task.openai',
        entity_name: 'OpenAI',
        description: 'AAC drops in the kitchen',
        answer: 'Try enabling Prefer SBC codec on this speaker.',
        analysis: 'AAC packet loss on congested channel.',
        skipped_suggestions_count: 1,
        parse_fallback: false,
        suggestions: [
          {
            scope: 'device',
            key: 'prefer_sbc',
            label: 'Prefer SBC codec (speaker)',
            value_type: 'boolean',
            current: false,
            proposed: true,
            requires_restart: false,
          },
        ],
      },
    })

    const w = await openDialog({ deviceId: 'spk-1' })
    await w.get('[data-troubleshoot-prompt-card]').trigger('click')
    await flushPromises()

    await w.get('[data-ai-entity-select]').setValue('ai_task.openai')
    await w.find('#troubleshoot-description').setValue('AAC drops in the kitchen')
    await w.get('[data-ask-ha-ai]').trigger('click')
    await flushPromises()

    expect(diagApi.startAiTroubleshoot).toHaveBeenCalledWith({
      description: 'AAC drops in the kitchen',
      device_id: 'spk-1',
      entity_id: 'ai_task.openai',
    })
    expect(w.get('[data-ai-answer]').text()).toContain('Prefer SBC codec')
    expect(w.find('[data-ai-skipped-note]').exists()).toBe(true)

    await w.get('[data-apply-ai-suggestions]').trigger('click')
    await flushPromises()
    expect(diagApi.applyTroubleshootChanges).toHaveBeenCalledWith(
      [{ scope: 'device', key: 'prefer_sbc', value: true }],
      'spk-1',
    )

    await w.get('[data-escalate-bugreport]').trigger('click')
    expect(w.emitted('report')![0]![0]).toMatchObject({
      description: 'AAC drops in the kitchen',
      aiAnalysis: 'AAC packet loss on congested channel.',
    })
  })

  it('shows retry state when HA AI job fails', async () => {
    diagApi.getTroubleshootContext.mockResolvedValue(
      baseContext({
        ha_available: true,
        reason: 'ok',
        ha_entities: [{ entity_id: 'ai_task.ollama', name: 'Local Ollama' }],
      }),
    )
    diagApi.startAiTroubleshoot.mockResolvedValue({
      id: 'job-err',
      kind: 'diagnostics.ai_troubleshoot',
      status: 'running',
      created_at: '',
      updated_at: '',
      progress: {},
    })
    waitForJob.mockResolvedValue({
      id: 'job-err',
      kind: 'diagnostics.ai_troubleshoot',
      status: 'failed',
      created_at: '',
      updated_at: '',
      progress: {},
      error: { code: 'ha_ai_failed', detail: 'Ollama timed out', status: 502 },
    })

    const w = await openDialog({ deviceId: 'spk-1' })
    await w.get('[data-troubleshoot-prompt-card]').trigger('click')
    await flushPromises()
    await w.find('#troubleshoot-description').setValue('Audio stops after 5 seconds')
    await w.get('[data-ask-ha-ai]').trigger('click')
    await flushPromises()

    expect(w.get('[data-testid="longop"]').attributes('data-status')).toBe('error')
    expect(w.text()).toContain('Ollama timed out')
  })
})
