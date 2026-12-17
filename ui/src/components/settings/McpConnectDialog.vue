<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Braces, Check, CheckCircle2, ClipboardCopy, Globe, KeyRound, PlugZap, Sparkles } from 'lucide-vue-next'
import { SbBadge, SbButton, SbDialog } from '@/kit'
import { issueToken, type McpProfile } from '@/api/auth'
import { ApiError, apiUrl } from '@/api/client'
import type { McpStatus } from '@/api/diagnostics'
import { useNotificationStore } from '@/stores/notifications'
import { copyToClipboard } from '@/utils/clipboard'

type OutputFormat = 'prompt' | 'json' | 'http'
type ActiveMcpProfile = Exclude<McpProfile, 'disabled'>

const props = defineProps<{
  modelValue: boolean
  status: McpStatus | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  tokenCreated: []
}>()

const open = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const { t } = useI18n()
const notifications = useNotificationStore()

const FORMATS: readonly OutputFormat[] = ['prompt', 'json', 'http']
const ACTIVE_PROFILES: readonly ActiveMcpProfile[] = ['read_only', 'control', 'troubleshoot']
const DEFAULT_TOKEN_LABEL = 'mcp-client'

const format = ref<OutputFormat>('prompt')
const profile = ref<ActiveMcpProfile>('control')
const endpointUrl = ref('')
const tokenLabel = ref(DEFAULT_TOKEN_LABEL)
const issuedToken = ref<string | null>(null)
const creating = ref(false)
const copied = ref(false)
const testing = ref(false)
const testResult = ref<{ ok: boolean; message: string } | null>(null)

function defaultEndpoint(): string {
  if (props.status?.direct_url) return props.status.direct_url
  if (typeof window !== 'undefined' && !window.location.pathname.includes('hassio_ingress')) {
    return `${window.location.origin}/mcp`
  }
  return 'http://sendspin-bridge.local:8080/mcp'
}

watch(
  () => props.modelValue,
  (isOpen) => {
    if (isOpen) {
      endpointUrl.value = defaultEndpoint()
      tokenLabel.value = DEFAULT_TOKEN_LABEL
      testResult.value = null
      copied.value = false
    } else {
      issuedToken.value = null
      testResult.value = null
    }
  },
)

watch(format, () => {
  copied.value = false
})

const cleanUrl = computed(() => endpointUrl.value.trim() || defaultEndpoint())
const authRequired = computed(() => props.status?.auth_required ?? true)
const placeholderToken = '<YOUR_MCP_TOKEN>'
const displayToken = computed(() => issuedToken.value || placeholderToken)
const needsAuthHeader = computed(() => Boolean(issuedToken.value) || authRequired.value || profile.value !== 'read_only')

const snippet = computed(() => {
  const url = cleanUrl.value
  const tok = displayToken.value
  const withHeader = needsAuthHeader.value

  if (format.value === 'json') {
    const serverCfg: Record<string, unknown> = { type: 'http', url }
    if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
    return JSON.stringify({ mcpServers: { 'sendspin-bt-bridge': serverCfg } }, null, 2)
  }

  if (format.value === 'http') {
    const lines = ['Transport: Streamable HTTP', 'Protocol: MCP 2025-03-26', `Endpoint URL: ${url}`]
    if (props.status?.internal_url && props.status.internal_url !== url) {
      lines.push(`Internal URL: ${props.status.internal_url}`)
    }
    lines.push(
      withHeader
        ? `Header: Authorization: Bearer ${tok}`
        : 'Authentication: none required (standalone auth disabled, read-only profile)',
    )
    return lines.join('\n')
  }

  // 'prompt' format: universal Streamable HTTP self-connect instructions
  const serverCfg: Record<string, unknown> = { type: 'http', url }
  if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
  const fallbackJson = JSON.stringify({ mcpServers: { 'sendspin-bt-bridge': serverCfg } })
  const headerLine = withHeader
    ? `- Header: Authorization: Bearer ${tok}`
    : '- Header: none required (standalone auth disabled, read-only profile)'

  return [
    'Connect to the Sendspin Bluetooth Bridge MCP server.',
    '',
    'Connection details:',
    '- Server name: sendspin-bt-bridge',
    '- Transport: Streamable HTTP (MCP 2025-03-26)',
    `- URL: ${url}`,
    headerLine,
    '',
    'Steps:',
    '1. Register this remote Streamable HTTP MCP server in your configuration (prefer environment/secret storage if supported).',
    '2. List tools and call bridge_status to confirm live connectivity.',
    '',
    'Generic JSON fallback:',
    fallbackJson,
  ].join('\n')
})

function toolCountFor(p: ActiveMcpProfile): number {
  const counts = props.status?.tool_counts
  if (counts && typeof counts[p] === 'number') return counts[p]
  return p === 'read_only' ? 10 : p === 'control' ? 16 : 17
}

async function generateToken() {
  creating.value = true
  try {
    const cleanLabel = tokenLabel.value.trim() || DEFAULT_TOKEN_LABEL
    const res = await issueToken(cleanLabel, profile.value)
    issuedToken.value = res.token
    emit('tokenCreated')
    notifications.success(t('settings.parts.mcpConnect.dialog.tokenReady'))
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : String(e))
  } finally {
    creating.value = false
  }
}

async function copySnippet() {
  const ok = await copyToClipboard(snippet.value)
  if (ok) {
    copied.value = true
    notifications.success(t('settings.parts.mcpConnect.dialog.copied'))
    setTimeout(() => {
      copied.value = false
    }, 2000)
  } else {
    notifications.info(t('settings.parts.mcpConnect.dialog.copyFallback'))
  }
}

function parseRpcPayload(ct: string, rawText: string): Record<string, unknown> {
  if (ct.includes('application/json')) return JSON.parse(rawText) as Record<string, unknown>
  for (const line of rawText.split(/\r?\n/)) {
    if (line.startsWith('data: ')) return JSON.parse(line.slice(6)) as Record<string, unknown>
  }
  return {}
}

async function testConnection() {
  testing.value = true
  testResult.value = null
  try {
    const headers: Record<string, string> = {
      Accept: 'application/json, text/event-stream',
      'Content-Type': 'application/json',
      'MCP-Protocol-Version': '2025-03-26',
    }
    if (issuedToken.value) {
      headers.Authorization = `Bearer ${issuedToken.value}`
    }
    const resp = await fetch(apiUrl('/mcp'), {
      method: 'POST',
      headers,
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
    })
    const text = await resp.text()
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`
      try {
        const parsed = JSON.parse(text) as { detail?: string; code?: string }
        if (parsed.detail) detail = parsed.detail
      } catch {
        /* keep HTTP status */
      }
      testResult.value = { ok: false, message: t('settings.parts.mcpConnect.dialog.testFailed', { detail }) }
      return
    }
    const parsed = parseRpcPayload(resp.headers.get('Content-Type') ?? '', text)
    const tools = (parsed.result as { tools?: unknown[] } | undefined)?.tools
    const count = Array.isArray(tools) ? tools.length : toolCountFor(profile.value)
    testResult.value = { ok: true, message: t('settings.parts.mcpConnect.dialog.testSuccess', { count }) }
  } catch (e) {
    testResult.value = {
      ok: false,
      message: t('settings.parts.mcpConnect.dialog.testFailed', { detail: e instanceof Error ? e.message : String(e) }),
    }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <SbDialog v-model="open" size="xl" :title="t('settings.parts.mcpConnect.dialog.title')">
    <div class="space-y-4 text-sm">
      <p class="text-[13px] text-text-secondary">{{ t('settings.parts.mcpConnect.dialog.subtitle') }}</p>

      <!-- Output format tabs -->
      <div>
        <p class="mb-1.5 text-xs font-medium tracking-wide text-text-secondary uppercase">
          {{ t('settings.parts.mcpConnect.dialog.formatLabel') }}
        </p>
        <div class="flex flex-wrap gap-1.5" role="tablist">
          <button
            v-for="f in FORMATS"
            :key="f"
            type="button"
            role="tab"
            :aria-selected="format === f"
            class="inline-flex items-center gap-1.5 rounded-(--radius-button) border px-3 py-1.5 text-xs font-medium transition-colors"
            :class="
              format === f
                ? 'border-primary bg-primary/12 text-primary-text'
                : 'border-border bg-surface-card text-text-secondary hover:bg-surface-secondary hover:text-text-primary'
            "
            @click="format = f"
          >
            <Sparkles v-if="f === 'prompt'" class="size-3.5" aria-hidden="true" />
            <Braces v-else-if="f === 'json'" class="size-3.5" aria-hidden="true" />
            <Globe v-else class="size-3.5" aria-hidden="true" />
            {{ t(`settings.parts.mcpConnect.dialog.formats.${f}`) }}
          </button>
        </div>
      </div>

      <!-- Profile selector -->
      <div>
        <p class="mb-1.5 text-xs font-medium tracking-wide text-text-secondary uppercase">
          {{ t('settings.parts.mcpConnect.dialog.profileLabel') }}
        </p>
        <div class="grid gap-2 sm:grid-cols-3">
          <button
            v-for="p in ACTIVE_PROFILES"
            :key="p"
            type="button"
            class="rounded-(--radius-card) border p-2.5 text-left transition-colors"
            :class="
              profile === p
                ? 'border-primary bg-primary/8'
                : 'border-border bg-surface-card hover:bg-surface-secondary/60'
            "
            @click="profile = p"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-medium text-text-primary">{{ t(`settings.parts.mcpConnect.mcpProfiles.${p}`) }}</span>
              <SbBadge variant="neutral">{{ t('settings.parts.mcpConnect.dialog.toolsCount', { count: toolCountFor(p) }) }}</SbBadge>
            </div>
            <p class="mt-1 text-xs text-text-secondary">{{ t(`settings.parts.mcpConnect.dialog.profileDesc.${p}`) }}</p>
          </button>
        </div>
      </div>

      <!-- Endpoint URL + HA Ingress notice -->
      <div class="space-y-1.5">
        <label for="mcp-wizard-url" class="block text-xs font-medium text-text-secondary">
          {{ t('settings.parts.mcpConnect.dialog.urlLabel') }}
        </label>
        <input
          id="mcp-wizard-url"
          v-model="endpointUrl"
          type="text"
          class="h-9 w-full rounded-(--radius-input) border border-border-strong bg-surface-card px-3 font-mono text-xs text-text-primary focus:border-primary"
        />
        <p v-if="status?.is_ha_addon" class="text-xs text-text-secondary">
          {{
            status.ingress_port_dynamic
              ? t('settings.parts.mcpConnect.haDynamicPortHint', { port: status.port })
              : t('settings.parts.mcpConnect.haDirectUrlHint')
          }}
        </p>
      </div>

      <!-- One-click token issuance -->
      <div class="rounded-(--radius-card) border border-border bg-surface-secondary/40 p-3">
        <div class="flex flex-wrap items-end gap-2">
          <div class="min-w-[12rem] flex-1">
            <label for="mcp-token-label" class="mb-1 block text-xs font-medium text-text-secondary">
              {{ t('settings.parts.mcpConnect.dialog.tokenNameLabel') }}
            </label>
            <input
              id="mcp-token-label"
              v-model="tokenLabel"
              maxlength="64"
              type="text"
              class="h-9 w-full rounded-(--radius-input) border border-border-strong bg-surface-card px-3 text-sm text-text-primary focus:border-primary"
            />
          </div>
          <SbButton variant="primary" size="sm" :loading="creating" @click="generateToken">
            <KeyRound class="size-3.5" aria-hidden="true" />
            {{
              issuedToken
                ? t('settings.parts.mcpConnect.dialog.regenerateToken')
                : t('settings.parts.mcpConnect.dialog.createToken')
            }}
          </SbButton>
        </div>
        <p v-if="issuedToken" class="mt-2 text-xs text-warning-text">
          {{ t('settings.parts.tokens.once') }}
        </p>
        <p v-else class="mt-1.5 text-xs text-text-secondary">
          {{ t('settings.parts.mcpConnect.dialog.tokenHint') }}
        </p>
      </div>

      <!-- Generated standard MCP setup snippet -->
      <div>
        <div class="mb-1.5 flex items-center justify-between gap-2">
          <span class="text-xs font-medium text-text-secondary">
            {{ t(`settings.parts.mcpConnect.dialog.outputLabel.${format}`) }}
          </span>
          <SbButton variant="outline" size="sm" @click="copySnippet">
            <Check v-if="copied" class="size-3.5 text-success" aria-hidden="true" />
            <ClipboardCopy v-else class="size-3.5" aria-hidden="true" />
            {{ copied ? t('settings.parts.mcpConnect.dialog.copiedBtn') : t('settings.parts.mcpConnect.dialog.copyBtn') }}
          </SbButton>
        </div>
        <pre
          data-testid="mcp-connect-snippet"
          class="max-h-60 overflow-auto rounded-(--radius-card) border border-border bg-code-bg p-3 font-mono text-xs whitespace-pre-wrap break-all text-code-text"
        >{{ snippet }}</pre>
      </div>

      <!-- Live connection test -->
      <div class="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
        <div class="min-w-0 flex-1">
          <p
            v-if="testResult"
            class="flex items-center gap-1.5 text-xs"
            :class="testResult.ok ? 'text-success-text' : 'text-error'"
          >
            <CheckCircle2 v-if="testResult.ok" class="size-4 shrink-0" aria-hidden="true" />
            <span>{{ testResult.message }}</span>
          </p>
        </div>
        <SbButton variant="outline" size="sm" :loading="testing" @click="testConnection">
          <PlugZap class="size-3.5" aria-hidden="true" />
          {{ t('settings.parts.mcpConnect.dialog.testBtn') }}
        </SbButton>
      </div>
    </div>
  </SbDialog>
</template>
