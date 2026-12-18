import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  deleteAssistantSession,
  fetchAssistantContext,
  getAssistantStatus,
  streamAssistantMessage,
  type AssistantEntitySummary,
  type AssistantMessage,
  type AssistantStatus,
  type AssistantToolCall,
  type EntityRef,
} from '@/api/assistant'
import { ApiError } from '@/api/client'
import { i18n } from '@/i18n'

let nextMsgSeq = 0

function samePrimaryEntity(a: EntityRef[], b: EntityRef): boolean {
  const first = a[0]
  return Boolean(first && first.kind === b.kind && first.id === b.id)
}

export const useAssistantStore = defineStore('assistant', () => {
  const open = ref(false)
  const sessionId = ref<string | null>(null)
  const entities = ref<EntityRef[]>([{ kind: 'bridge', id: 'self' }])
  const entitySummaries = ref<AssistantEntitySummary[]>([])
  const contextMarkdown = ref('')
  const exportPrompt = ref('')
  const messages = ref<AssistantMessage[]>([])
  const status = ref<AssistantStatus | null>(null)
  const selectedAgentId = ref<string | null>(null)
  const loadingContext = ref(false)
  const streaming = ref(false)
  const streamingPhase = ref<'idle' | 'context' | 'thinking'>('idle')
  const streamingText = ref('')
  const activeTools = ref<AssistantToolCall[]>([])
  const error = ref<string | null>(null)

  let activeController: AbortController | null = null

  const primarySummary = computed(() => entitySummaries.value[0] ?? null)
  const canQueryLive = computed(() => {
    if (!status.value || status.value.enabled === false || status.value.provider === 'disabled') return false
    if (status.value.provider === 'openai_compatible') return Boolean(status.value.openai_compatible?.configured)
    return status.value.provider === 'ha' && (status.value.ha.ha_entities.length ?? 0) > 0
  })

  async function loadStatus(): Promise<AssistantStatus | null> {
    try {
      const data = await getAssistantStatus()
      status.value = data
      if (!selectedAgentId.value || !data.ha.ha_entities.some((e) => e.entity_id === selectedAgentId.value)) {
        selectedAgentId.value = data.ha.ha_entities[0]?.entity_id ?? null
      }
      return data
    } catch {
      return null
    }
  }

  async function refreshContext(opts: { question?: string; mode?: 'inspect' | 'chat' } = {}): Promise<void> {
    loadingContext.value = true
    error.value = null
    try {
      const locale = String(i18n.global.locale.value || 'en')
      const res = await fetchAssistantContext(entities.value, {
        question: opts.question,
        mode: opts.mode ?? 'inspect',
        language: locale,
      })
      entitySummaries.value = res.entities
      contextMarkdown.value = res.markdown
      exportPrompt.value = res.prompt
    } catch (e) {
      error.value = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e)
    } finally {
      loadingContext.value = false
    }
  }

  async function resetSession() {
    stopStreaming()
    const sid = sessionId.value
    sessionId.value = null
    messages.value = []
    error.value = null
    if (sid) {
      await deleteAssistantSession(sid).catch(() => undefined)
    }
  }

  async function openForEntity(entity: EntityRef, opts: { autoInspect?: boolean } = {}) {
    const isSame = samePrimaryEntity(entities.value, entity)
    if (!isSame) {
      await resetSession()
      entities.value = [entity]
    }
    open.value = true
    await Promise.all([loadStatus(), refreshContext()])
    if (opts.autoInspect && canQueryLive.value && messages.value.length === 0) {
      await send('', 'inspect')
    }
  }

  async function attachEntity(entity: EntityRef) {
    if (entities.value.some((e) => e.kind === entity.kind && e.id === entity.id)) return
    if (entities.value.length >= 4) return
    entities.value = [...entities.value, entity]
    await refreshContext()
  }

  async function detachEntity(index: number) {
    if (entities.value.length <= 1) return
    entities.value = entities.value.filter((_, idx) => idx !== index)
    await refreshContext()
  }

  function stopStreaming() {
    if (activeController) {
      activeController.abort()
      activeController = null
    }
    streaming.value = false
    streamingPhase.value = 'idle'
    streamingText.value = ''
    activeTools.value = []
  }

  function upsertToolCall(call: AssistantToolCall) {
    const idx = activeTools.value.findIndex((t) => t.name === call.name && t.status === 'running')
    if (idx !== -1) {
      activeTools.value = activeTools.value.map((t, i) => (i === idx ? call : t))
    } else {
      activeTools.value = [...activeTools.value, call]
    }
  }

  async function send(text: string, mode: 'inspect' | 'chat' = 'chat') {
    const cleanText = text.trim()
    if (!cleanText && mode !== 'inspect') return

    error.value = null
    const kind = entities.value[0]?.kind
    const scopedInspectKey = kind ? `assistant.quickPromptsByKind.${kind}.inspect` : ''
    const displayUserText =
      cleanText ||
      String(
        scopedInspectKey && i18n.global.te(scopedInspectKey)
          ? i18n.global.t(scopedInspectKey)
          : i18n.global.t('assistant.quickPrompts.inspect'),
      )

    const userMsg: AssistantMessage = {
      id: `msg-${++nextMsgSeq}`,
      role: 'user',
      content: displayUserText,
      at: new Date().toISOString(),
    }
    messages.value = [...messages.value, userMsg]

    stopStreaming()
    const controller = new AbortController()
    activeController = controller
    streaming.value = true
    streamingPhase.value = 'context'

    let receivedReply = false
    try {
      const locale = String(i18n.global.locale.value || 'en')
      await streamAssistantMessage(
        {
          entities: entities.value,
          question: cleanText,
          session_id: sessionId.value,
          mode,
          agent_id: selectedAgentId.value,
          language: locale,
        },
        {
          onContext(ctx) {
            sessionId.value = ctx.session_id
            entitySummaries.value = ctx.entities
            contextMarkdown.value = ctx.markdown
            exportPrompt.value = ctx.prompt
            streamingPhase.value = 'thinking'
          },
          onDelta(delta) {
            streamingPhase.value = 'thinking'
            streamingText.value += delta.text
          },
          onToolCall(tc) {
            streamingPhase.value = 'thinking'
            upsertToolCall(tc)
          },
          onMessage(msg) {
            receivedReply = true
            sessionId.value = msg.session_id
            messages.value = [
              ...messages.value,
              {
                id: `msg-${++nextMsgSeq}`,
                role: 'assistant',
                content: msg.text,
                at: new Date().toISOString(),
                agentId: msg.agent_id,
                conversationId: msg.conversation_id,
                toolCalls: msg.tool_calls?.length ? msg.tool_calls : activeTools.value.length ? [...activeTools.value] : undefined,
              },
            ]
            streamingText.value = ''
            activeTools.value = []
          },
          onError(err) {
            error.value = err.detail || err.code
          },
          onDone() {
            streamingPhase.value = 'idle'
          },
        },
        controller.signal,
      )
      if (!receivedReply && !error.value) {
        error.value = String(i18n.global.t('assistant.emptyReply'))
      }
    } catch (e) {
      if ((e as { name?: string })?.name === 'AbortError') return
      error.value = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e)
    } finally {
      if (activeController === controller) activeController = null
      streaming.value = false
      streamingPhase.value = 'idle'
    }
  }

  return {
    open,
    sessionId,
    entities,
    entitySummaries,
    contextMarkdown,
    exportPrompt,
    messages,
    status,
    selectedAgentId,
    loadingContext,
    streaming,
    streamingPhase,
    streamingText,
    activeTools,
    error,
    primarySummary,
    canQueryLive,
    loadStatus,
    refreshContext,
    openForEntity,
    attachEntity,
    detachEntity,
    send,
    stopStreaming,
    resetSession,
  }
})
