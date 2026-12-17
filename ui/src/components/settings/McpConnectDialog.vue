<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Bot, Check, CheckCircle2, ClipboardCopy, KeyRound, PlugZap, Sparkles, Terminal, Wrench } from 'lucide-vue-next'
import { SbBadge, SbButton, SbDialog } from '@/kit'
import { issueToken, type McpProfile } from '@/api/auth'
import { ApiError, apiUrl } from '@/api/client'
import type { McpStatus } from '@/api/diagnostics'
import { useNotificationStore } from '@/stores/notifications'
import { copyToClipboard } from '@/utils/clipboard'

type ClientPreset = 'prompt' | 'claude_code' | 'json' | 'vscode' | 'home_assistant'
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

const PRESET_DEFAULT_LABELS: Record<ClientPreset, string> = {
  prompt: 'mcp-ai-agent',
  claude_code: 'mcp-claude-code',
  json: 'mcp-cursor',
  vscode: 'mcp-vscode',
  home_assistant: 'mcp-home-assistant',
}

const PRESETS: readonly ClientPreset[] = ['prompt', 'claude_code', 'json', 'vscode', 'home_assistant']
const ACTIVE_PROFILES: readonly ActiveMcpProfile[] = ['read_only', 'control', 'troubleshoot']

const preset = ref<ClientPreset>('prompt')
const profile = ref<ActiveMcpProfile>('control')
const endpointUrl = ref('')
const tokenLabel = ref(PRESET_DEFAULT_LABELS.prompt)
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
      tokenLabel.value = PRESET_DEFAULT_LABELS[preset.value]
      testResult.value = null
      copied.value = false
    } else {
      issuedToken.value = null
      testResult.value = null
    }
  },
)

watch(preset, (next, prev) => {
  if (tokenLabel.value === PRESET_DEFAULT_LABELS[prev]) {
    tokenLabel.value = PRESET_DEFAULT_LABELS[next]
  }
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

  if (preset.value === 'claude_code') {
    if (!withHeader) return `claude mcp add --transport http sendspin-bt-bridge "${url}"`
    return `claude mcp add --transport http sendspin-bt-bridge "${url}" --header "Authorization: Bearer ${tok}"`
  }

  if (preset.value === 'json') {
    const serverCfg: Record<string, unknown> = { url }
    if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
    return JSON.stringify({ mcpServers: { 'sendspin-bt-bridge': serverCfg } }, null, 2)
  }

  if (preset.value === 'vscode') {
    const serverCfg: Record<string, unknown> = { type: 'http', url }
    if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
    return JSON.stringify({ servers: { 'sendspin-bt-bridge': serverCfg } }, null, 2)
  }

  if (preset.value === 'home_assistant') {
    const haUrl = props.status?.internal_url || url
    return [
      `URL: ${haUrl}`,
      withHeader ? `Authorization: Bearer ${tok}` : 'Authentication: not required in standalone read-only mode',
    ].join('\n')
  }

  // 'prompt' preset: universal self-connecting instructions for any MCP-capable AI agent
  const serverCfg: Record<string, unknown> = { url }
  if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
  const fallbackJson = JSON.stringify({ mcpServers: { 'sendspin-bt-bridge': serverCfg } })
  const headerLine = withHeader
    ? `- Header: Authorization: Bearer ${tok}`
    : '- Header: none required (standalone auth disabled, read-only profile)'

  return [
    'Connect yourself to the Sendspin Bluetooth Bridge MCP server.',
    '',
    'Connection details:',
    '- Server name: sendspin-bt-bridge',
    '- Transport: Streamable HTTP (type: "http")',
    `- URL: ${url}`,
    headerLine,
    '',
    'Steps:',
    '1. Add this remote Streamable HTTP MCP server to your MCP configuration (prefer environment/secret storage if available).',
    '2. List tools and call bridge_status to confirm live connectivity.',
    '',
    'Generic JSON fallback:',
    fallbackJson,
  ].join('\n')
})

function toolCountFor(p: ActiveMcpProfile): number {
  const counts = props.status?.tool_counts
  if (counts && typeof counts[p] === 'number') return counts[p]
  return p === 'read_only' ? 7 : p === 'control' ? 13 : 14
}

async function generateToken() {
  creating.value = true
  try {
    const cleanLabel = tokenLabel.value.trim() || PRESET_DEFAULT_LABELS[preset.value]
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

      <!-- Client preset tabs -->
      <div>
        <p class="mb-1.5 text-xs font-medium tracking-wide text-text-secondary uppercase">
          {{ t('settings.parts.mcpConnect.dialog.clientLabel') }}
        </p>
        <div class="flex flex-wrap gap-1.5" role="tablist">
          <button
            v-for="p in PRESETS"
            :key="p"
            type="button"
            role="tab"
            :aria-selected="preset === p"
            class="inline-flex items-center gap-1.5 rounded-(--radius-button) border px-3 py-1.5 text-xs font-medium transition-colors"
            :class="
              preset === p
                ? 'border-primary bg-primary/12 text-primary-text'
                : 'border-border bg-surface-card text-text-secondary hover:bg-surface-secondary hover:text-text-primary'
            "
            @click="preset = p"
          >
            <Sparkles v-if="p === 'prompt'" class="size-3.5" aria-hidden="true" />
            <Terminal v-else-if="p === 'claude_code'" class="size-3.5" aria-hidden="true" />
            <Wrench v-else-if="p === 'home_assistant'" class="size-3.5" aria-hidden="true" />
            <Bot v-else class="size-3.5" aria-hidden="true" />
            {{ t(`settings.parts.mcpConnect.dialog.presets.${p}`) }}
          </button>
        </div>
      </div>

      <!-- Profile selector -->
      <div v-if="preset !== 'home_assistant'">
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
              <span class="font-medium text-text-primary">{{ t(`settings.parts.tokens.mcpProfiles.${p}`) }}</span>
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

      <!-- Home Assistant specific guidance -->
      <div
        v-if="preset === 'home_assistant'"
        class="rounded-(--radius-card) border border-info/30 bg-info/8 p-3 text-xs text-text-secondary"
      >
        <p class="font-medium text-text-primary">{{ t('settings.parts.mcpConnect.dialog.haGuideTitle') }}</p>
        <ol class="mt-1.5 list-decimal space-y-1 pl-4">
          <li>{{ t('settings.parts.mcpConnect.dialog.haStep1') }}</li>
          <li>{{ t('settings.parts.mcpConnect.dialog.haStep2') }}</li>
          <li>{{ t('settings.parts.mcpConnect.dialog.haStep3') }}</li>
        </ol>
      </div>

      <!-- Generated snippet / self-connect prompt -->
      <div>
        <div class="mb-1.5 flex items-center justify-between gap-2">
          <span class="text-xs font-medium text-text-secondary">
            {{ t(`settings.parts.mcpConnect.dialog.outputLabel.${preset}`) }}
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
