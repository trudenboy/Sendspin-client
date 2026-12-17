import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import en from '@/i18n/locales/en.json'
import AiAssistantDrawer from '@/components/assistant/AiAssistantDrawer.vue'
import { useAssistantStore } from '@/stores/assistant'

const assistantApi = vi.hoisted(() => ({
  getAssistantStatus: vi.fn(),
  fetchAssistantContext: vi.fn(),
  streamAssistantMessage: vi.fn(),
  deleteAssistantSession: vi.fn().mockResolvedValue({ deleted: true }),
}))
const copyMock = vi.hoisted(() => vi.fn().mockResolvedValue(true))

vi.mock('@/api/assistant', () => assistantApi)
vi.mock('@/utils/clipboard', () => ({ copyToClipboard: copyMock }))

function mountDrawer() {
  return mount(AiAssistantDrawer, {
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })],
      stubs: { Teleport: true },
    },
  })
}

describe('AiAssistantDrawer', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('shows context preview, entity pills, and prompt-only fallback copy when HA AI is absent', async () => {
    assistantApi.getAssistantStatus.mockResolvedValue({
      provider: 'prompt_only',
      ha: { ha_available: false, ha_entities: [], reason: 'not_ha_runtime' },
      mcp_enabled: false,
      supported_entity_kinds: ['bridge', 'player'],
    })
    assistantApi.fetchAssistantContext.mockResolvedValue({
      entities: [
        {
          kind: 'player',
          id: 'spk-1',
          label: 'Kitchen JBL',
          title: 'Kitchen JBL',
          status_badge: 'ok',
          state: { connected: true },
          relations: {},
          capabilities: ['reconnect'],
          signals: {},
          quick_prompt_ids: ['inspect', 'audio_dropouts'],
        },
        {
          kind: 'bt_controller',
          id: 'hci0',
          label: 'hci0',
          title: 'hci0',
          status_badge: 'powered_off',
          state: { powered: false },
          relations: {},
          capabilities: ['toggle_power'],
          signals: {},
          quick_prompt_ids: ['inspect'],
        },
      ],
      markdown: '### Kitchen JBL (`player:spk-1`)\n- **state**: {"connected": true}',
      prompt: 'PROMPT_EXPORT_PAYLOAD',
    })

    const w = mountDrawer()
    const store = useAssistantStore()
    await store.openForEntity({ kind: 'player', id: 'spk-1', label: 'Kitchen JBL' })
    await store.attachEntity({ kind: 'bt_controller', id: 'hci0', label: 'hci0' })
    await flushPromises()

    expect(w.findAll('[data-testid="assistant-entity-pill"]')).toHaveLength(2)
    expect(w.find('[data-testid="assistant-prompt-only-banner"]').exists()).toBe(true)

    await w.get('[data-testid="assistant-toggle-context"]').trigger('click')
    expect(w.get('[data-testid="assistant-context-preview"]').text()).toContain('Kitchen JBL')

    await w.get('[data-testid="assistant-copy-prompt"]').trigger('click')
    await flushPromises()
    expect(copyMock).toHaveBeenCalledWith('PROMPT_EXPORT_PAYLOAD')

    // Detach second entity
    await w.findAll('[aria-label="Remove entity from context"]')[1]!.trigger('click')
    await flushPromises()
    expect(assistantApi.fetchAssistantContext).toHaveBeenCalledTimes(3)
  })

  it('runs quick inspect and follow-up chat turn via SSE stream handler', async () => {
    assistantApi.getAssistantStatus.mockResolvedValue({
      provider: 'ha',
      ha: {
        ha_available: true,
        ha_entities: [{ entity_id: 'conversation.deepseek', name: 'DeepSeek' }],
        reason: 'ok',
      },
      mcp_enabled: true,
      supported_entity_kinds: ['bridge', 'player'],
    })
    assistantApi.fetchAssistantContext.mockResolvedValue({
      entities: [
        {
          kind: 'bt_controller',
          id: 'hci0',
          label: 'hci0',
          title: 'hci0',
          status_badge: 'powered_off',
          state: { powered: false },
          relations: {},
          capabilities: ['toggle_power'],
          signals: {},
          quick_prompt_ids: ['inspect', 'power_and_bonds'],
        },
      ],
      markdown: '### hci0',
      prompt: 'PROMPT',
    })
    assistantApi.streamAssistantMessage.mockImplementation(async (payload, handlers) => {
      handlers.onContext?.({
        session_id: 'sess-1',
        agent_id: 'conversation.deepseek',
        entities: [
          {
            kind: 'bt_controller',
            id: 'hci0',
            label: 'hci0',
            title: 'hci0',
            status_badge: 'powered_off',
            state: { powered: false },
            relations: {},
            capabilities: ['toggle_power'],
            signals: {},
            quick_prompt_ids: ['inspect', 'power_and_bonds'],
          },
        ],
        markdown: '### hci0',
        prompt: 'PROMPT',
      })
      handlers.onMessage?.({
        session_id: 'sess-1',
        agent_id: 'conversation.deepseek',
        conversation_id: 'ha-conv-1',
        text: payload.mode === 'inspect' ? 'Adapter is powered off.' : 'Follow-up answer.',
      })
      handlers.onDone?.()
    })

    const w = mountDrawer()
    const store = useAssistantStore()
    await store.openForEntity({ kind: 'bt_controller', id: 'hci0', label: 'hci0' })
    await flushPromises()

    const chips = w.findAll('[data-testid="assistant-quick-chip"]')
    expect(chips[0]!.text()).toBe('Adapter state & attached speakers')
    await chips[0]!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Adapter is powered off.')

    await w.get('textarea').setValue('How to fix it?')
    await w.get('textarea').trigger('keydown', { key: 'Enter' })
    await flushPromises()

    expect(assistantApi.streamAssistantMessage).toHaveBeenLastCalledWith(
      expect.objectContaining({
        session_id: 'sess-1',
        question: 'How to fix it?',
        mode: 'chat',
      }),
      expect.any(Object),
      expect.any(AbortSignal),
    )
    expect(w.text()).toContain('Follow-up answer.')
  })

  it('renders formatted Markdown cleanly and streams incremental deltas with tool_call badges', async () => {
    assistantApi.getAssistantStatus.mockResolvedValue({
      provider: 'openai_compatible',
      configured_provider: 'openai_compatible',
      ha: { ha_available: false, ha_entities: [], reason: 'not_ha_runtime' },
      openai_compatible: { configured: true, base_url_configured: true, model: 'llama3.2' },
      mcp_enabled: false,
      supported_entity_kinds: ['bridge', 'player'],
    })
    assistantApi.fetchAssistantContext.mockResolvedValue({
      entities: [
        {
          kind: 'bridge',
          id: 'self',
          label: 'Home Bridge',
          title: 'Home Bridge',
          status_badge: 'ok',
          state: {},
          relations: {},
          capabilities: ['inspect_speakers'],
          signals: {},
          quick_prompt_ids: ['inspect'],
        },
      ],
      markdown: '### Home Bridge',
      prompt: 'PROMPT',
    })
    assistantApi.streamAssistantMessage.mockImplementation(async (_payload, handlers) => {
      handlers.onContext?.({
        session_id: 'sess-oai',
        agent_id: 'llama3.2',
        entities: [],
        markdown: '### Home Bridge',
        prompt: 'PROMPT',
      })
      handlers.onToolCall?.({ name: 'bridge_status', status: 'running' })
      handlers.onToolCall?.({ name: 'bridge_status', status: 'ok' })
      handlers.onDelta?.({ text: 'Streaming ' })
      handlers.onDelta?.({ text: 'reply.' })
      handlers.onMessage?.({
        session_id: 'sess-oai',
        agent_id: 'llama3.2',
        text: '**Streaming** reply:\n\n- `Step 1`: Check speaker',
        tool_calls: [{ name: 'bridge_status', status: 'ok' }],
      })
      handlers.onDone?.()
    })

    const w = mountDrawer()
    const store = useAssistantStore()
    await store.openForEntity({ kind: 'bridge', id: 'self', label: 'Home Bridge' })
    await flushPromises()

    expect(w.get('[data-testid="assistant-model-badge"]').text()).toBe('llama3.2')
    await w.findAll('[data-testid="assistant-quick-chip"]')[0]!.trigger('click')
    await flushPromises()

    expect(w.get('[data-testid="assistant-msg-tools"]').text()).toContain('bridge_status')
    const mdHtml = w.get('[data-testid="assistant-msg-markdown"]').element.innerHTML
    expect(mdHtml).toContain('<strong>Streaming</strong>')
    expect(mdHtml).toContain('<ul><li><code>Step 1</code>: Check speaker</li></ul>')
  })
})
