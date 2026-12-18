import { ApiError, apiUrl, getCsrfToken, type Problem } from './client'

export type EntityKind =
  | 'bridge'
  | 'player'
  | 'bt_controller'
  | 'bt_device'
  | 'audio_card'
  | 'audio_sink'
  | 'audio_source'
  | 'sync_group'
  | 'source_mode'
  | 'setting'
  | 'issue'

export interface EntityRef {
  kind: EntityKind
  id: string
  label?: string
}

export interface HaAiEntity {
  entity_id: string
  name: string
}

export interface AssistantStatus {
  enabled?: boolean
  provider: 'ha' | 'openai_compatible' | 'prompt_only' | 'disabled'
  configured_provider?: 'auto' | 'ha' | 'openai_compatible' | 'prompt_only'
  ha: {
    ha_available: boolean
    ha_entities: HaAiEntity[]
    reason: string
  }
  openai_compatible?: {
    configured: boolean
    base_url_configured: boolean
    model: string
  }
  mcp_enabled: boolean
  supported_entity_kinds: EntityKind[]
}

export interface AiProviderTestResult {
  ok: boolean
  models: string[]
  configured_model_found: boolean
}

export interface AssistantEntitySummary {
  kind: EntityKind
  id: string
  label: string
  title: string
  status_badge: string
  state: Record<string, unknown>
  relations: Record<string, unknown>
  capabilities: string[]
  signals: Record<string, unknown>
  quick_prompt_ids: string[]
}

export interface AssistantContextResponse {
  entities: AssistantEntitySummary[]
  markdown: string
  prompt: string
}

export interface AssistantToolCall {
  name: string
  status: 'running' | 'ok' | 'error'
}

export interface AssistantMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  at: string
  agentId?: string | null
  conversationId?: string | null
  toolCalls?: AssistantToolCall[]
}

export interface AssistantStreamHandlers {
  onContext?: (payload: {
    session_id: string
    agent_id: string
    entities: AssistantEntitySummary[]
    markdown: string
    prompt: string
  }) => void
  onDelta?: (payload: { text: string }) => void
  onToolCall?: (payload: AssistantToolCall) => void
  onMessage?: (payload: {
    session_id: string
    agent_id: string
    conversation_id?: string | null
    text: string
    tool_calls?: AssistantToolCall[]
  }) => void
  onError?: (payload: { code: string; detail: string }) => void
  onDone?: () => void
}

function headersFor(method: string, extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json', ...extra }
  const csrf = getCsrfToken()
  if (csrf && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method.toUpperCase())) {
    headers['X-CSRF-Token'] = csrf
  }
  return headers
}

async function parseError(resp: Response): Promise<ApiError> {
  try {
    const body = (await resp.json()) as Partial<Problem>
    if (body && typeof body === 'object' && typeof body.code === 'string') {
      return new ApiError({ status: resp.status, ...body, code: body.code })
    }
  } catch {
    /* ignore non-JSON body */
  }
  return new ApiError({
    status: resp.status,
    code: resp.status === 0 ? 'network_error' : 'http_error',
    title: resp.statusText || 'Request failed',
  })
}

async function requestJson<T>(path: string, method: 'GET' | 'POST' | 'DELETE', body?: unknown): Promise<T> {
  const headers = headersFor(method, body !== undefined ? { 'Content-Type': 'application/json' } : undefined)
  const resp = await fetch(apiUrl(path), {
    method,
    credentials: 'same-origin',
    headers,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  })
  if (!resp.ok) throw await parseError(resp)
  return (await resp.json()) as T
}

export function getAssistantStatus(): Promise<AssistantStatus> {
  return requestJson<AssistantStatus>('/api/v1/assistant/status', 'GET')
}

export function testAiProvider(payload: {
  base_url?: string
  api_key?: string
  model?: string
} = {}): Promise<AiProviderTestResult> {
  return requestJson<AiProviderTestResult>('/api/v1/assistant/test', 'POST', payload)
}

export function fetchAssistantContext(
  entities: EntityRef[],
  opts: { question?: string; mode?: 'inspect' | 'chat'; language?: string } = {},
): Promise<AssistantContextResponse> {
  return requestJson<AssistantContextResponse>('/api/v1/assistant/context', 'POST', {
    entities,
    question: opts.question ?? '',
    mode: opts.mode ?? 'inspect',
    language: opts.language,
  })
}

export function deleteAssistantSession(sessionId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/v1/assistant/sessions/${encodeURIComponent(sessionId)}`, 'DELETE')
}

function dispatchSseFrame(rawFrame: string, handlers: AssistantStreamHandlers) {
  let eventName = 'message'
  const dataLines: string[] = []
  for (const rawLine of rawFrame.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(':')) continue
    if (rawLine.startsWith('event:')) {
      eventName = rawLine.slice(6).trim()
    } else if (rawLine.startsWith('data:')) {
      dataLines.push(rawLine.slice(5).trimStart())
    }
  }
  if (!dataLines.length) return
  const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
  if (eventName === 'context') {
    handlers.onContext?.(payload as Parameters<NonNullable<AssistantStreamHandlers['onContext']>>[0])
  } else if (eventName === 'delta') {
    handlers.onDelta?.(payload as { text: string })
  } else if (eventName === 'tool_call') {
    handlers.onToolCall?.(payload as unknown as AssistantToolCall)
  } else if (eventName === 'message') {
    handlers.onMessage?.(payload as Parameters<NonNullable<AssistantStreamHandlers['onMessage']>>[0])
  } else if (eventName === 'error') {
    handlers.onError?.(payload as { code: string; detail: string })
  } else if (eventName === 'done') {
    handlers.onDone?.()
  }
}

export async function streamAssistantMessage(
  payload: {
    entities: EntityRef[]
    question: string
    session_id?: string | null
    mode?: 'inspect' | 'chat'
    agent_id?: string | null
    language?: string | null
  },
  handlers: AssistantStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const resp = await fetch(apiUrl('/api/v1/assistant/messages/stream'), {
    method: 'POST',
    credentials: 'same-origin',
    signal,
    headers: headersFor('POST', {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
    }),
    body: JSON.stringify(payload),
  })
  if (!resp.ok) throw await parseError(resp)

  if (!resp.body) {
    const text = await resp.text()
    for (const frame of text.split(/\r?\n\r?\n/)) {
      if (frame.trim()) dispatchSseFrame(frame, handlers)
    }
    return
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let sepIdx = buffer.indexOf('\n\n')
    while (sepIdx !== -1) {
      const frame = buffer.slice(0, sepIdx)
      buffer = buffer.slice(sepIdx + 2)
      if (frame.trim()) dispatchSseFrame(frame, handlers)
      sepIdx = buffer.indexOf('\n\n')
    }
  }
  const rest = buffer + decoder.decode()
  for (const frame of rest.split(/\n\n+/)) {
    if (frame.trim()) dispatchSseFrame(frame, handlers)
  }
}
