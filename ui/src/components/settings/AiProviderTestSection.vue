<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { testAiProvider } from '@/api/assistant'
import { ApiError } from '@/api/client'
import { SbBadge, SbButton } from '@/kit'
import { getPath } from '@/settings/layout'
import { useConfigStore } from '@/stores/config'
import SettingsRow from './SettingsRow.vue'

const { t } = useI18n()
const configStore = useConfigStore()
const running = ref(false)
const result = ref<{ ok: boolean; summary: string } | null>(null)

const visible = computed(() => {
  const cfg = (configStore.config ?? {}) as Record<string, unknown>
  if (getPath(cfg, 'AI_ENABLED') !== true) return false
  const provider = String(getPath(cfg, 'AI_PROVIDER') ?? 'auto')
  const url = String(getPath(cfg, 'AI_BASE_URL') ?? '').trim()
  return ['auto', 'openai_compatible'].includes(provider) && url.length > 0
})

async function run() {
  running.value = true
  result.value = null
  try {
    const cfg = (configStore.config ?? {}) as Record<string, unknown>
    const res = await testAiProvider({
      base_url: String(getPath(cfg, 'AI_BASE_URL') ?? '').trim(),
      api_key: String(getPath(cfg, 'AI_API_KEY') ?? ''),
      model: String(getPath(cfg, 'AI_MODEL') ?? '').trim(),
    })
    const summary = res.configured_model_found
      ? t('settings.parts.aiProviderTest.okModelFound', { count: res.models.length })
      : res.models.length > 0
        ? t('settings.parts.aiProviderTest.okModels', { count: res.models.length })
        : t('settings.parts.aiProviderTest.okConnected')
    result.value = { ok: true, summary }
  } catch (e) {
    result.value = { ok: false, summary: e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e) }
  } finally {
    running.value = false
  }
}
</script>

<template>
  <SettingsRow
    v-if="visible"
    :label="t('settings.parts.aiProviderTest.label')"
    :help="result?.summary || t('settings.parts.aiProviderTest.help')"
  >
    <div class="flex items-center gap-2">
      <SbBadge v-if="result" :tone="result.ok ? 'success' : 'error'" size="sm">
        {{ result.ok ? t('settings.parts.aiProviderTest.ok') : t('settings.parts.aiProviderTest.failed') }}
      </SbBadge>
      <SbButton variant="outline" size="sm" :loading="running" @click="run">
        {{ t('settings.parts.aiProviderTest.run') }}
      </SbButton>
    </div>
  </SettingsRow>
</template>
