<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Braces, Check, CheckCircle2, ClipboardCopy, Eye, EyeOff, Globe, KeyRound, PlugZap, Sparkles } from 'lucide-vue-next'
import { SbButton, SbDialog } from '@/kit'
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

const selectedFormat = ref<OutputFormat | null>(null)
const profile = ref<ActiveMcpProfile>('control')
const endpointUrl = ref('')
const tokenLabel = ref(DEFAULT_TOKEN_LABEL)
const tokenInput = ref('')
const issuedOnce = ref(false)
const showToken = ref(false)
const creating = ref(false)
const copiedToken = ref(false)
const copiedSnippet = ref(false)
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
      copiedToken.value = false
      copiedSnippet.value = false
    } else {
      selectedFormat.value = null
      tokenInput.value = ''
      issuedOnce.value = false
      showToken.value = false
      testResult.value = null
    }
  },
)

watch(selectedFormat, () => {
  copiedSnippet.value = false
})

const cleanUrl = computed(() => endpointUrl.value.trim() || defaultEndpoint())
const authRequired = computed(() => props.status?.auth_required ?? true)
const activeToken = computed(() => tokenInput.value.trim())
const placeholderToken = '<YOUR_MCP_TOKEN>'
const displayToken = computed(() => activeToken.value || placeholderToken)
const needsAuthHeader = computed(() => Boolean(activeToken.value) || authRequired.value || profile.value !== 'read_only')

const snippet = computed(() => {
  const fmt = selectedFormat.value
  if (!fmt) return ''
  const url = cleanUrl.value
  const tok = displayToken.value
  const withHeader = needsAuthHeader.value

  if (fmt === 'json') {
    const serverCfg: Record<string, unknown> = { type: 'http', url }
    if (withHeader) serverCfg.headers = { Authorization: `Bearer ${tok}` }
    return JSON.stringify({ mcpServers: { 'sendspin-bt-bridge': serverCfg } }, null, 2)
  }

  if (fmt === 'http') {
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

function toggleFormat(fmt: OutputFormat) {
  selectedFormat.value = selectedFormat.value === fmt ? null : fmt
}

async function generateToken() {
  creating.value = true
  try {
    const cleanLabel = tokenLabel.value.trim() || DEFAULT_TOKEN_LABEL
    const res = await issueToken(cleanLabel, profile.value)
    tokenInput.value = res.token
    issuedOnce.value = true
    showToken.value = false
    emit('tokenCreated')
    notifications.success(t('settings.parts.mcpConnect.dialog.tokenReady'))
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : String(e))
  } finally {
    creating.value = false
  }
}

async function copyTokenValue() {
  if (!activeToken.value) return
  const ok = await copyToClipboard(activeToken.value)
  if (ok) {
    copiedToken.value = true
    notifications.success(t('settings.parts.mcpConnect.dialog.tokenCopied'))
    setTimeout(() => {
      copiedToken.value = false
    }, 2000)
  } else {
    notifications.info(t('settings.parts.mcpConnect.dialog.copyFallback'))
  }
}

async function copySnippet() {
  if (!snippet.value) return
  const ok = await copyToClipboard(snippet.value)
  if (ok) {
    copiedSnippet.value = true
    notifications.success(t('settings.parts.mcpConnect.dialog.copied'))
    setTimeout(() => {
      copiedSnippet.value = false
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
    if (activeToken.value) {
      headers.Authorization = `Bearer ${activeToken.value}`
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
  <SbDialog v-model="open" size="lg" :title="t('settings.parts.mcpConnect.dialog.title')">
    <div class="space-y-3.5 text-sm">
      <!-- 1. Endpoint URL + Live connection check -->
      <div class="space-y-1.5">
        <label for="mcp-wizard-url" class="block text-xs font-medium text-text-secondary">
          {{ t('settings.parts.mcpConnect.dialog.urlLabel') }}
        </label>
        <div class="flex flex-wrap items-center gap-2">
          <input
            id="mcp-wizard-url"
            v-model="endpointUrl"
            type="text"
            class="h-9 min-w-[14rem] flex-1 rounded-(--radius-input) border border-border-strong bg-surface-card px-3 font-mono text-xs text-text-primary focus:border-primary"
          />
          <SbButton variant="outline" size="sm" :loading="testing" @click="testConnection">
            <PlugZap class="size-3.5" aria-hidden="true" />
            {{ t('settings.parts.mcpConnect.dialog.testBtn') }}
          </SbButton>
        </div>
        <p
          v-if="testResult"
          data-testid="mcp-test-result"
          class="flex items-center gap-1.5 text-xs"
          :class="testResult.ok ? 'text-success-text' : 'text-error'"
        >
          <CheckCircle2 v-if="testResult.ok" class="size-3.5 shrink-0" aria-hidden="true" />
          <span>{{ testResult.message }}</span>
        </p>
        <p v-if="status?.is_ha_addon && status.ingress_port_dynamic" class="text-xs text-text-secondary">
          {{ t('settings.parts.mcpConnect.haDynamicPortHint', { port: status.port }) }}
        </p>
      </div>

      <!-- 2. Compact capability profile selector -->
      <div class="space-y-1.5">
        <p class="text-xs font-medium text-text-secondary">
          {{ t('settings.parts.mcpConnect.dialog.profileLabel') }}
        </p>
        <div class="grid grid-cols-3 gap-1.5" role="radiogroup" :aria-label="t('settings.parts.mcpConnect.dialog.profileLabel')">
          <button
            v-for="p in ACTIVE_PROFILES"
            :key="p"
            type="button"
            role="radio"
            :aria-checked="profile === p"
            class="inline-flex min-w-0 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-(--radius-button) border px-2.5 py-1.5 text-xs font-medium transition-colors"
            :class="
              profile === p
                ? 'border-primary bg-primary/12 text-primary-text'
                : 'border-border bg-surface-card text-text-secondary hover:bg-surface-secondary hover:text-text-primary'
            "
            @click="profile = p"
          >
            <span class="truncate">{{ t(`settings.parts.mcpConnect.dialog.profileShort.${p}`) }}</span>
            <span class="shrink-0 rounded-full bg-surface-secondary px-1.5 py-0.5 text-[11px] tabular-nums text-text-secondary">
              {{ toolCountFor(p) }}
            </span>
          </button>
        </div>
        <p class="text-xs text-text-secondary">{{ t(`settings.parts.mcpConnect.dialog.profileDesc.${profile}`) }}</p>
      </div>

      <!-- 3. Token issuance + Dedicated Bearer token field -->
      <div class="space-y-2 rounded-(--radius-card) border border-border bg-surface-secondary/35 p-3">
        <div class="flex flex-wrap items-end gap-2">
          <div class="min-w-[10rem] flex-1">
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
              issuedOnce
                ? t('settings.parts.mcpConnect.dialog.regenerateToken')
                : t('settings.parts.mcpConnect.dialog.createToken')
            }}
          </SbButton>
        </div>

        <div class="space-y-1">
          <label for="mcp-token-value" class="block text-xs font-medium text-text-secondary">
            {{ t('settings.parts.mcpConnect.dialog.tokenValueLabel') }}
          </label>
          <div class="flex items-center gap-1.5">
            <input
              id="mcp-token-value"
              v-model="tokenInput"
              data-testid="mcp-token-input"
              :type="showToken ? 'text' : 'password'"
              :placeholder="t('settings.parts.mcpConnect.dialog.tokenPlaceholder')"
              autocomplete="off"
              class="h-9 min-w-0 flex-1 rounded-(--radius-input) border border-border-strong bg-surface-card px-3 font-mono text-xs text-text-primary placeholder:font-sans placeholder:text-text-disabled focus:border-primary"
            />
            <SbButton
              variant="outline"
              size="sm"
              data-testid="mcp-token-toggle"
              :title="showToken ? t('settings.parts.mcpConnect.dialog.hideToken') : t('settings.parts.mcpConnect.dialog.showToken')"
              :aria-label="showToken ? t('settings.parts.mcpConnect.dialog.hideToken') : t('settings.parts.mcpConnect.dialog.showToken')"
              @click="showToken = !showToken"
            >
              <EyeOff v-if="showToken" class="size-3.5" aria-hidden="true" />
              <Eye v-else class="size-3.5" aria-hidden="true" />
            </SbButton>
            <SbButton
              variant="outline"
              size="sm"
              data-testid="mcp-token-copy"
              :disabled="!activeToken"
              @click="copyTokenValue"
            >
              <Check v-if="copiedToken" class="size-3.5 text-success" aria-hidden="true" />
              <ClipboardCopy v-else class="size-3.5" aria-hidden="true" />
              {{ copiedToken ? t('settings.parts.mcpConnect.dialog.copiedBtn') : t('settings.parts.mcpConnect.dialog.copyBtn') }}
            </SbButton>
          </div>
          <p v-if="issuedOnce" class="text-xs text-warning-text">{{ t('settings.parts.tokens.once') }}</p>
        </div>
      </div>

      <!-- 4. Standard connection snippets — expanded on demand by format button -->
      <div class="space-y-2 border-t border-border pt-3">
        <p class="text-xs font-medium text-text-secondary">
          {{ t('settings.parts.mcpConnect.dialog.formatLabel') }}
        </p>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="f in FORMATS"
              :key="f"
              type="button"
              data-testid="mcp-format-btn"
              :data-format="f"
              :aria-pressed="selectedFormat === f"
              class="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-(--radius-button) border px-2.5 text-xs font-medium transition-colors"
              :class="
                selectedFormat === f
                  ? 'border-primary bg-primary/12 text-primary-text'
                  : 'border-border bg-surface-card text-text-secondary hover:bg-surface-secondary hover:text-text-primary'
              "
              @click="toggleFormat(f)"
            >
              <Sparkles v-if="f === 'prompt'" class="size-3.5" aria-hidden="true" />
              <Braces v-else-if="f === 'json'" class="size-3.5" aria-hidden="true" />
              <Globe v-else class="size-3.5" aria-hidden="true" />
              {{ t(`settings.parts.mcpConnect.dialog.formats.${f}`) }}
            </button>
          </div>
          <SbButton
            v-if="selectedFormat"
            variant="outline"
            size="sm"
            data-testid="mcp-snippet-copy"
            @click="copySnippet"
          >
            <Check v-if="copiedSnippet" class="size-3.5 text-success" aria-hidden="true" />
            <ClipboardCopy v-else class="size-3.5" aria-hidden="true" />
            {{ copiedSnippet ? t('settings.parts.mcpConnect.dialog.copiedBtn') : t('settings.parts.mcpConnect.dialog.copyBtn') }}
          </SbButton>
        </div>

        <pre
          v-if="selectedFormat"
          data-testid="mcp-connect-snippet"
          class="max-h-56 overflow-auto rounded-(--radius-card) border border-border bg-code-bg p-3 font-mono text-xs whitespace-pre-wrap break-all text-code-text"
        >{{ snippet }}</pre>
      </div>
    </div>
  </SbDialog>
</template>
