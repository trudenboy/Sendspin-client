<script setup lang="ts">
import { confirmAction } from '@/composables/useActionPolicy'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Check, ClipboardCopy, Info, Sparkles, Trash2 } from 'lucide-vue-next'
import { listTokens, revokeToken, updateTokenMcpProfile, type McpProfile } from '@/api/auth'
import { ApiError, type Schemas } from '@/api/client'
import { getMcpStatus, type McpStatus } from '@/api/diagnostics'
import { SbBadge, SbButton } from '@/kit'
import { useConfigStore } from '@/stores/config'
import { useNotificationStore } from '@/stores/notifications'
import { getPath } from '@/settings/layout'
import { copyToClipboard } from '@/utils/clipboard'
import McpConnectDialog from './McpConnectDialog.vue'

const { t, locale } = useI18n()
const configStore = useConfigStore()
const notifications = useNotificationStore()

const MCP_PROFILES: readonly McpProfile[] = ['disabled', 'read_only', 'control', 'troubleshoot']

const status = ref<McpStatus | null>(null)
const tokens = ref<Schemas['TokenRecord'][]>([])
const dialogOpen = ref(false)
const copiedUrl = ref(false)
const updatingId = ref<string | null>(null)

const draftEnabled = computed(() => getPath(configStore.config as Record<string, unknown>, 'MCP_ENABLED') === true)
const liveEnabled = computed(() => status.value?.enabled === true)
const visible = computed(() => draftEnabled.value || liveEnabled.value)
const mcpTokens = computed(() => tokens.value.filter((tok) => (tok.mcp_profile ?? 'disabled') !== 'disabled'))

async function refresh() {
  try {
    status.value = await getMcpStatus()
  } catch {
    /* keep settings screen usable if diagnostics status temporarily fails */
  }
  try {
    tokens.value = (await listTokens()).tokens
  } catch {
    tokens.value = []
  }
}

onMounted(refresh)
watch(
  () => [configStore.originalConfig?.MCP_ENABLED, configStore.originalConfig?.MCP_HA_DISCOVERY_PROFILE],
  refresh,
)

async function changeProfile(id: string, profile: McpProfile) {
  updatingId.value = id
  try {
    await updateTokenMcpProfile(id, profile)
    notifications.success(t('settings.parts.mcpConnect.profileUpdated'))
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : String(e))
  } finally {
    updatingId.value = null
    await refresh()
  }
}

async function revoke(id: string) {
  const ok = await confirmAction('token.revoke', {
    title: t('settings.parts.tokens.revoke'),
    message: t('settings.parts.tokens.revokeConfirm'),
    confirmLabel: t('settings.parts.tokens.revoke'),
  })
  if (!ok) return
  try {
    await revokeToken(id)
    await refresh()
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : String(e))
  }
}

async function copyDirectUrl() {
  if (!status.value?.direct_url) return
  const ok = await copyToClipboard(status.value.direct_url)
  if (ok) {
    copiedUrl.value = true
    notifications.success(t('settings.parts.mcpConnect.urlCopied'))
    setTimeout(() => {
      copiedUrl.value = false
    }, 2000)
  }
}

function when(value?: string | null) {
  return value ? new Date(value).toLocaleString(locale.value, { dateStyle: 'medium', timeStyle: 'short' }) : '—'
}
</script>

<template>
  <div v-if="visible" class="py-3">
    <!-- User toggled MCP_ENABLED on in the draft form, not saved yet -->
    <div
      v-if="draftEnabled && !liveEnabled"
      class="flex items-start gap-2 rounded-(--radius-card) border border-info/30 bg-info/8 px-3 py-2.5 text-xs text-text-secondary"
    >
      <Info class="mt-0.5 size-4 shrink-0 text-info" aria-hidden="true" />
      <span>{{ t('settings.parts.mcpConnect.saveFirst') }}</span>
    </div>

    <!-- Live MCP server card -->
    <div v-else-if="status" class="rounded-(--radius-card) border border-border bg-surface-secondary/35 p-3.5">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0 flex-1 space-y-1.5">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-sm font-medium text-text-primary">{{ t('settings.parts.mcpConnect.title') }}</span>
            <SbBadge tone="warning" size="sm" data-testid="mcp-experimental-badge">{{ t('common.experimental') }}</SbBadge>
            <SbBadge variant="success" dot>{{ t('settings.parts.mcpConnect.activeBadge') }}</SbBadge>
            <SbBadge v-if="status.is_ha_addon" :variant="status.ha_discovery.announced ? 'success' : 'neutral'">
              {{
                status.ha_discovery.announced
                  ? t('settings.parts.mcpConnect.haAnnounced')
                  : t('settings.parts.mcpConnect.haNotAnnounced')
              }}
            </SbBadge>
            <SbBadge variant="neutral">
              {{ t('settings.parts.mcpConnect.tokensCount', { count: status.active_tokens_count }) }}
            </SbBadge>
          </div>
          <p class="text-xs text-text-secondary">{{ t('settings.parts.mcpConnect.help') }}</p>
        </div>

        <SbButton variant="primary" size="sm" @click="dialogOpen = true">
          <Sparkles class="size-3.5" aria-hidden="true" />
          {{ t('settings.parts.mcpConnect.connectBtn') }}
        </SbButton>
      </div>

      <div class="mt-3 flex flex-wrap items-center gap-2">
        <span class="text-xs text-text-secondary">{{ t('settings.parts.mcpConnect.directUrlLabel') }}</span>
        <code class="min-w-0 flex-1 truncate rounded bg-code-bg px-2 py-1 font-mono text-xs text-code-text">
          {{ status.direct_url }}
        </code>
        <SbButton variant="outline" size="sm" icon :title="t('settings.parts.tokens.copy')" @click="copyDirectUrl">
          <Check v-if="copiedUrl" class="size-3.5 text-success" aria-hidden="true" />
          <ClipboardCopy v-else class="size-3.5" aria-hidden="true" />
        </SbButton>
      </div>

      <p v-if="status.is_ha_addon" class="mt-2 text-xs text-text-secondary">
        {{
          status.ingress_port_dynamic
            ? t('settings.parts.mcpConnect.haDynamicPortHint', { port: status.port })
            : t('settings.parts.mcpConnect.haDirectUrlHint')
        }}
      </p>

      <div v-if="mcpTokens.length" data-testid="mcp-active-tokens" class="mt-3 border-t border-border pt-3">
        <p class="text-xs font-medium text-text-primary">{{ t('settings.parts.mcpConnect.tokensHeading') }}</p>
        <p class="mt-0.5 text-xs text-text-secondary">{{ t('settings.parts.mcpConnect.tokensHelp') }}</p>
        <ul class="mt-2 divide-y divide-border rounded-(--radius-card) border border-border bg-surface-card">
          <li v-for="tok in mcpTokens" :key="tok.id ?? ''" class="flex flex-wrap items-center justify-between gap-3 px-3 py-2">
            <div class="min-w-0 flex-1">
              <p class="truncate text-sm font-medium text-text-primary">{{ tok.label || tok.id }}</p>
              <p class="text-xs text-text-secondary">
                {{ t('settings.parts.tokens.created', { when: when(tok.created) }) }} ·
                {{ t('settings.parts.tokens.lastUsed', { when: when(tok.last_used) }) }}
              </p>
            </div>
            <div class="flex items-center gap-2">
              <select
                :value="tok.mcp_profile ?? 'disabled'"
                :disabled="updatingId === tok.id"
                :aria-label="t('settings.parts.mcpConnect.mcpProfile')"
                class="h-8 rounded-(--radius-input) border border-border-strong bg-surface-card px-2 text-xs text-text-primary focus:border-primary"
                @change="tok.id && changeProfile(tok.id, ($event.target as HTMLSelectElement).value as McpProfile)"
              >
                <option v-for="p in MCP_PROFILES" :key="p" :value="p">
                  {{ t(`settings.parts.mcpConnect.mcpProfiles.${p}`) }}
                </option>
              </select>
              <SbButton variant="ghost" size="sm" icon :title="t('settings.parts.tokens.revoke')" @click="tok.id && revoke(tok.id)">
                <Trash2 class="text-error" />
              </SbButton>
            </div>
          </li>
        </ul>
      </div>
    </div>

    <McpConnectDialog v-model="dialogOpen" :status="status" @token-created="refresh" />
  </div>
</template>
