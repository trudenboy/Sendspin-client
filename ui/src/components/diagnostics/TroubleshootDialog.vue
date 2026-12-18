<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { SbBadge, SbButton, SbCard, SbDialog, SbSpinner } from '@/kit'
import LongOperation from '@/components/LongOperation.vue'
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  Bug,
  CheckCircle2,
  ClipboardCopy,
  Info,
  Sparkles,
  Stethoscope,
  Wrench,
} from 'lucide-vue-next'
import {
  applyTroubleshootChanges,
  buildTroubleshootPrompt,
  getTroubleshootContext,
  startAiTroubleshoot,
  type AiTroubleshootResult,
  type TroubleshootAction,
  type TroubleshootContext,
  type TroubleshootSettingChange,
  type TroubleshootSymptom,
} from '@/api/diagnostics'
import { useAsyncJob } from '@/composables/useAsyncJob'
import { useBridgeStore } from '@/stores/bridge'
import { useNotificationStore } from '@/stores/notifications'
import { useGuidanceActions } from '@/composables/useGuidanceActions'
import { copyToClipboard } from '@/utils/clipboard'
import { ApiError } from '@/api/client'

export interface TroubleshootReportPayload {
  description?: string
  aiAnalysis?: string
  troubleshootSummary?: string
}

const props = withDefaults(
  defineProps<{
    deviceId?: string | null
  }>(),
  { deviceId: null },
)

const model = defineModel<boolean>({ default: false })

const emit = defineEmits<{
  report: [payload: TroubleshootReportPayload]
  openTiming: [deviceId: string]
}>()

const { t } = useI18n()
const bridge = useBridgeStore()
const notifications = useNotificationStore()
const { run: runGuidance } = useGuidanceActions()
const aiJob = useAsyncJob<AiTroubleshootResult>()

type Step = 'symptoms' | 'symptom' | 'prompt' | 'ai_thinking' | 'ai_result'
const step = ref<Step>('symptoms')
const selectedDeviceId = ref<string | null>(props.deviceId ?? null)
const context = ref<TroubleshootContext | null>(null)
const selectedSymptomId = ref<TroubleshootSymptom['id'] | null>(null)
const selectedChangeKeys = ref<string[]>([])
const appliedSummary = ref<string[]>([])

const loading = ref(false)
const loadError = ref(false)
const applying = ref(false)
const actionBusy = ref<string | null>(null)

const description = ref('')
const promptCopying = ref(false)
const copiedPromptMeta = ref<{ chars: number; redacted: number } | null>(null)

const selectedAiEntityId = ref<string>('')
const aiResult = ref<AiTroubleshootResult | null>(null)
const selectedAiChangeKeys = ref<string[]>([])

const effectiveDeviceId = computed(() => props.deviceId ?? selectedDeviceId.value)
const aiDisabled = computed(() => context.value?.ai?.reason === 'ai_disabled')
const haAvailable = computed(() => Boolean(context.value?.ai?.ha_available && context.value?.ai?.ha_entities?.length))
const haEntities = computed(() => context.value?.ai?.ha_entities ?? [])
const selectedAiEntity = computed(
  () => haEntities.value.find((e) => e.entity_id === selectedAiEntityId.value) ?? haEntities.value[0] ?? null,
)

const speakerChoices = computed(() =>
  bridge.devices.map((d) => ({ id: d.id, name: d.name || d.bluetooth?.mac || d.id })),
)

const activeSymptom = computed<TroubleshootSymptom | null>(
  () => context.value?.symptoms.find((s) => s.id === selectedSymptomId.value) ?? null,
)

function changeKey(c: TroubleshootSettingChange): string {
  return `${c.scope}:${c.key}`
}

async function loadContext() {
  loading.value = true
  loadError.value = false
  try {
    const loaded = await getTroubleshootContext(effectiveDeviceId.value)
    context.value = loaded
    if (loaded.ai?.ha_entities?.length && !loaded.ai.ha_entities.some((e) => e.entity_id === selectedAiEntityId.value)) {
      selectedAiEntityId.value = loaded.ai.ha_entities[0]!.entity_id
    }
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

watch(model, async (open) => {
  if (!open) return
  step.value = 'symptoms'
  selectedSymptomId.value = null
  selectedDeviceId.value = props.deviceId ?? null
  selectedChangeKeys.value = []
  selectedAiChangeKeys.value = []
  appliedSummary.value = []
  description.value = ''
  copiedPromptMeta.value = null
  aiResult.value = null
  await loadContext()
}, { immediate: true })

watch(selectedDeviceId, async () => {
  if (!model.value || props.deviceId) return
  selectedSymptomId.value = null
  step.value = 'symptoms'
  await loadContext()
})

function openSymptom(symptom: TroubleshootSymptom) {
  selectedSymptomId.value = symptom.id
  selectedChangeKeys.value = symptom.suggested_changes.map(changeKey)
  step.value = 'symptom'
}

function openPromptStep() {
  copiedPromptMeta.value = null
  step.value = 'prompt'
}

function formatSettingValue(val: boolean | number | string): string {
  if (typeof val === 'boolean') return val ? t('common.on') : t('common.off')
  return String(val)
}

async function runSymptomAction(action: TroubleshootAction) {
  if (action.key === 'open_device_timing' && effectiveDeviceId.value) {
    emit('openTiming', effectiveDeviceId.value)
    model.value = false
    return
  }
  actionBusy.value = action.key
  try {
    await runGuidance({
      key: action.key,
      label: action.label,
      device_names: action.device_names,
      check_key: action.check_key,
    })
    appliedSummary.value.push(`Action: ${action.label}`)
    if (action.key.startsWith('open_')) {
      model.value = false
    } else {
      await loadContext()
    }
  } finally {
    actionBusy.value = null
  }
}

async function applyChangesList(changes: TroubleshootSettingChange[], chosenKeys: string[]) {
  const chosen = changes.filter((c) => chosenKeys.includes(changeKey(c)))
  if (!chosen.length) return

  applying.value = true
  try {
    const res = await applyTroubleshootChanges(
      chosen.map((c) => ({ scope: c.scope, key: c.key, value: c.proposed })),
      effectiveDeviceId.value,
    )
    for (const c of chosen) {
      appliedSummary.value.push(`${c.label}: ${formatSettingValue(c.current)} -> ${formatSettingValue(c.proposed)}`)
    }
    notifications.success(t('troubleshoot.appliedSuccess'))
    if (res.restart_needed) {
      notifications.warning(t('settings.restartNeeded'))
    }
    await bridge.refresh()
    await loadContext()
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : t('common.error'))
  } finally {
    applying.value = false
  }
}

async function applySelected() {
  const sym = activeSymptom.value
  if (!sym) return
  await applyChangesList(sym.suggested_changes, selectedChangeKeys.value)
}

async function applyAiSuggestions() {
  if (!aiResult.value) return
  await applyChangesList(aiResult.value.suggestions, selectedAiChangeKeys.value)
}

async function askHomeAssistantAi() {
  const clean = description.value.trim()
  if (clean.length < 3) return
  step.value = 'ai_thinking'
  aiResult.value = null
  const result = await aiJob.start(() =>
    startAiTroubleshoot({
      description: clean,
      device_id: effectiveDeviceId.value,
      entity_id: selectedAiEntity.value?.entity_id ?? null,
    }),
  )
  if (result) {
    aiResult.value = result
    selectedAiChangeKeys.value = result.suggestions.map(changeKey)
    step.value = 'ai_result'
  }
}

async function copySanitizedPrompt() {
  if (!description.value.trim()) return
  promptCopying.value = true
  try {
    const res = await buildTroubleshootPrompt(description.value.trim(), effectiveDeviceId.value)
    const ok = await copyToClipboard(res.prompt)
    if (ok) {
      copiedPromptMeta.value = { chars: res.char_count, redacted: res.redacted_count }
      notifications.success(t('troubleshoot.promptCopied'))
    } else {
      notifications.error(t('bugreport.copyFailed'))
    }
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : t('common.error'))
  } finally {
    promptCopying.value = false
  }
}

function escalateToBugReport() {
  const summaryLines: string[] = []
  if (context.value?.target) {
    summaryLines.push(`Target: ${context.value.target.name} (${context.value.target.kind})`)
  }
  if (activeSymptom.value) {
    summaryLines.push(`Symptom: ${t(`troubleshoot.symptoms.${activeSymptom.value.id}.title`)}`)
  }
  if (appliedSummary.value.length > 0) {
    summaryLines.push(...appliedSummary.value.map((s) => `- ${s}`))
  }
  emit('report', {
    description: aiResult.value?.description || description.value.trim() || undefined,
    aiAnalysis: aiResult.value?.analysis || undefined,
    troubleshootSummary: summaryLines.length ? summaryLines.join('\n') : undefined,
  })
  model.value = false
}

function toggleKey(list: string[], key: string) {
  const idx = list.indexOf(key)
  if (idx >= 0) list.splice(idx, 1)
  else list.push(key)
}
</script>

<template>
  <SbDialog v-model="model" :title="t('troubleshoot.title')" width="max-w-xl">
    <div class="space-y-4">
      <!-- Target selector (when launched bridge-wide with speakers configured) -->
      <div v-if="!deviceId && speakerChoices.length > 0 && step !== 'ai_thinking'" class="flex flex-wrap items-center gap-2">
        <label for="troubleshoot-target" class="text-xs font-medium text-text-secondary">
          {{ t('troubleshoot.targetLabel') }}
        </label>
        <select
          id="troubleshoot-target"
          v-model="selectedDeviceId"
          class="flex-1 rounded-lg border border-border bg-surface-primary px-2.5 py-1.5 text-sm text-text-primary focus:border-primary"
        >
          <option :value="null">{{ t('troubleshoot.targetBridge') }}</option>
          <option v-for="s in speakerChoices" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </div>

      <!-- Loading / Error -->
      <div v-if="loading" class="flex items-center justify-center py-8">
        <SbSpinner size="md" :label="t('common.loading')" />
      </div>

      <div
        v-else-if="loadError"
        data-troubleshoot-error
        role="alert"
        class="flex items-center justify-between gap-2 rounded-lg bg-error/10 p-3 text-sm text-error"
      >
        <span>{{ t('troubleshoot.loadFailed') }}</span>
        <SbButton size="sm" variant="outline" @click="loadContext">{{ t('settings.retry') }}</SbButton>
      </div>

      <!-- Step 1: Pick a symptom -->
      <template v-else-if="step === 'symptoms' && context">
        <p class="text-sm text-text-secondary">{{ t('troubleshoot.pickSymptom') }}</p>

        <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <button
            v-for="sym in context.symptoms"
            :key="sym.id"
            type="button"
            :data-symptom="sym.id"
            class="flex flex-col items-start gap-1 rounded-(--radius-card) border border-border bg-surface-card p-3 text-left transition-colors hover:border-primary hover:bg-surface-secondary/50"
            @click="openSymptom(sym)"
          >
            <div class="flex w-full items-center justify-between gap-2">
              <span class="text-sm font-medium text-text-primary">
                {{ t(`troubleshoot.symptoms.${sym.id}.title`) }}
              </span>
              <SbBadge v-if="sym.has_automated_fixes" tone="warning" size="sm">
                {{ t('troubleshoot.fixAvailable') }}
              </SbBadge>
            </div>
            <span class="text-xs text-text-secondary">
              {{ t(`troubleshoot.symptoms.${sym.id}.desc`) }}
            </span>
          </button>
        </div>

        <!-- Describe in your own words (HA AI or Copy prompt) -->
        <button
          type="button"
          data-troubleshoot-prompt-card
          class="flex w-full items-center justify-between gap-3 rounded-(--radius-card) border border-dashed border-primary/40 bg-primary/5 p-3 text-left transition-colors hover:bg-primary/10"
          @click="openPromptStep"
        >
          <div class="flex items-start gap-2.5">
            <Bot v-if="haAvailable" class="mt-0.5 size-4 shrink-0 text-primary-text" aria-hidden="true" />
            <Sparkles v-else class="mt-0.5 size-4 shrink-0 text-primary-text" aria-hidden="true" />
            <div>
              <div class="flex flex-wrap items-center gap-2">
                <p class="text-sm font-medium text-text-primary">
                  {{ haAvailable ? t('troubleshoot.ai.cardTitle') : t('troubleshoot.describeCard.title') }}
                </p>
                <SbBadge v-if="haAvailable" tone="warning" size="sm">
                  {{ t('common.experimental') }}
                </SbBadge>
                <SbBadge v-if="haAvailable && selectedAiEntity" tone="info" size="sm">
                  {{ selectedAiEntity.name }}
                </SbBadge>
              </div>
              <p class="text-xs text-text-secondary">
                {{ haAvailable ? t('troubleshoot.ai.cardDesc') : t('troubleshoot.describeCard.desc') }}
              </p>
            </div>
          </div>
        </button>
      </template>

      <!-- Step 2: Symptom details, findings, actions, settings -->
      <template v-else-if="step === 'symptom' && activeSymptom">
        <div class="flex items-center gap-2">
          <SbButton variant="ghost" size="sm" @click="step = 'symptoms'">
            <template #icon-left><ArrowLeft class="size-3.5" /></template>
            {{ t('common.back') }}
          </SbButton>
          <h3 class="text-sm font-semibold text-text-primary">
            {{ t(`troubleshoot.symptoms.${activeSymptom.id}.title`) }}
          </h3>
        </div>

        <!-- Live findings -->
        <div v-if="activeSymptom.findings.length > 0" class="space-y-2">
          <div
            v-for="f in activeSymptom.findings"
            :key="f.code"
            class="flex items-start gap-2 rounded-lg border p-2.5 text-sm"
            :class="
              f.severity === 'error'
                ? 'border-error/40 bg-error/10 text-text-primary'
                : f.severity === 'warning'
                  ? 'border-warning/40 bg-warning/10 text-text-primary'
                  : 'border-border bg-surface-secondary/50 text-text-primary'
            "
          >
            <AlertTriangle v-if="f.severity !== 'info'" class="mt-0.5 size-4 shrink-0 text-warning-text" aria-hidden="true" />
            <Info v-else class="mt-0.5 size-4 shrink-0 text-info" aria-hidden="true" />
            <span>{{ t(`troubleshoot.findings.${f.code}`, f.params) }}</span>
          </div>
        </div>

        <!-- Action buttons -->
        <div v-if="activeSymptom.actions.length > 0" class="flex flex-wrap gap-2">
          <SbButton
            v-for="act in activeSymptom.actions"
            :key="act.key"
            variant="outline"
            size="sm"
            :loading="actionBusy === act.key"
            @click="runSymptomAction(act)"
          >
            <template #icon-left><Wrench class="size-3.5" /></template>
            {{ t(`troubleshoot.actions.${act.key}`, act.label) }}
          </SbButton>
        </div>

        <!-- Suggested setting changes -->
        <SbCard v-if="activeSymptom.suggested_changes.length > 0" padding="sm">
          <div class="space-y-2.5">
            <p class="text-xs font-semibold uppercase tracking-wider text-text-secondary">
              {{ t('troubleshoot.suggestedSettings') }}
            </p>
            <label
              v-for="chg in activeSymptom.suggested_changes"
              :key="changeKey(chg)"
              class="flex cursor-pointer items-start gap-2.5 rounded-md border border-border/70 p-2 text-sm hover:bg-surface-secondary/40"
            >
              <input
                type="checkbox"
                class="mt-1 size-4 accent-primary"
                :checked="selectedChangeKeys.includes(changeKey(chg))"
                @change="toggleKey(selectedChangeKeys, changeKey(chg))"
              />
              <div class="min-w-0 flex-1 space-y-0.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-medium text-text-primary">{{ chg.label }}</span>
                  <span class="font-mono text-xs text-text-secondary">
                    {{ formatSettingValue(chg.current) }} → {{ formatSettingValue(chg.proposed) }}
                  </span>
                  <SbBadge v-if="chg.requires_restart" tone="info" size="sm">
                    {{ t('troubleshoot.restartBadge') }}
                  </SbBadge>
                </div>
                <p v-if="chg.reason" class="text-xs text-text-secondary">{{ chg.reason }}</p>
              </div>
            </label>
            <div class="flex justify-end">
              <SbButton
                size="sm"
                :loading="applying"
                :disabled="selectedChangeKeys.length === 0"
                data-apply-troubleshoot
                @click="applySelected"
              >
                {{ t('troubleshoot.applySelected') }}
              </SbButton>
            </div>
          </div>
        </SbCard>

        <!-- Generic tip when nothing automated remains -->
        <p
          v-if="!activeSymptom.findings.length && !activeSymptom.suggested_changes.length"
          class="flex items-start gap-2 rounded-lg border border-border bg-surface-secondary/40 p-3 text-sm text-text-secondary"
        >
          <CheckCircle2 class="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
          <span>{{ t(`troubleshoot.symptoms.${activeSymptom.id}.tip`) }}</span>
        </p>
      </template>

      <!-- Step 3: Describe in your own words (HA AI Task or Copy Prompt) -->
      <template v-else-if="step === 'prompt'">
        <div class="flex items-center gap-2">
          <SbButton variant="ghost" size="sm" @click="step = 'symptoms'">
            <template #icon-left><ArrowLeft class="size-3.5" /></template>
            {{ t('common.back') }}
          </SbButton>
          <h3 class="text-sm font-semibold text-text-primary">
            {{ haAvailable ? t('troubleshoot.ai.cardTitle') : t('troubleshoot.describeCard.title') }}
          </h3>
          <SbBadge v-if="haAvailable" tone="warning" size="sm">
            {{ t('common.experimental') }}
          </SbBadge>
        </div>

        <!-- Entity picker when Home Assistant exposes multiple ai_task.* entities -->
        <div v-if="haAvailable && haEntities.length > 1" class="flex flex-wrap items-center gap-2">
          <label for="troubleshoot-ai-entity" class="text-xs font-medium text-text-secondary">
            {{ t('troubleshoot.ai.entityLabel') }}
          </label>
          <select
            id="troubleshoot-ai-entity"
            v-model="selectedAiEntityId"
            data-ai-entity-select
            class="flex-1 rounded-lg border border-border bg-surface-primary px-2.5 py-1.5 text-sm text-text-primary focus:border-primary"
          >
            <option v-for="e in haEntities" :key="e.entity_id" :value="e.entity_id">
              {{ e.name }} ({{ e.entity_id }})
            </option>
          </select>
        </div>

        <p v-if="haAvailable && selectedAiEntity" data-ha-ai-privacy class="text-xs text-text-secondary">
          {{ t('troubleshoot.ai.privacyNote', { entity: `${selectedAiEntity.name} (${selectedAiEntity.entity_id})` }) }}
        </p>
        <p v-else class="text-xs text-text-secondary">
          {{ t('troubleshoot.privacyNote') }}
        </p>

        <div>
          <label for="troubleshoot-description" class="mb-1 block text-xs font-medium text-text-secondary">
            {{ t('troubleshoot.describeLabel') }}
          </label>
          <textarea
            id="troubleshoot-description"
            v-model="description"
            rows="4"
            maxlength="1000"
            class="w-full rounded-lg border border-border bg-surface-primary px-3 py-2 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary"
            :placeholder="t('troubleshoot.describePlaceholder')"
          />
        </div>

        <p v-if="!haAvailable" class="text-xs text-text-tertiary">
          {{ aiDisabled ? t('troubleshoot.ai.disabledHint') : t('troubleshoot.ai.unavailableHint') }}
        </p>

        <div v-if="copiedPromptMeta" data-prompt-copied class="rounded-lg bg-success/10 p-2.5 text-xs text-success">
          {{ t('troubleshoot.promptCopiedMeta', copiedPromptMeta) }}
        </div>

        <div class="flex flex-wrap items-center justify-end gap-2">
          <SbButton
            :variant="haAvailable ? 'ghost' : 'primary'"
            size="sm"
            :loading="promptCopying"
            :disabled="!description.trim()"
            data-copy-prompt
            @click="copySanitizedPrompt"
          >
            <template #icon-left><ClipboardCopy class="size-3.5" /></template>
            {{ haAvailable ? t('troubleshoot.ai.copyInstead') : t('troubleshoot.copyPrompt') }}
          </SbButton>
          <SbButton
            v-if="haAvailable"
            variant="primary"
            size="sm"
            :disabled="description.trim().length < 3"
            data-ask-ha-ai
            @click="askHomeAssistantAi"
          >
            <template #icon-left><Bot class="size-3.5" /></template>
            {{ t('troubleshoot.ai.askButton') }}
          </SbButton>
        </div>
      </template>

      <!-- Step 4: HA AI async progress / error -->
      <template v-else-if="step === 'ai_thinking'">
        <div class="flex items-center gap-2">
          <SbButton variant="ghost" size="sm" :disabled="aiJob.loading.value" @click="step = 'prompt'">
            <template #icon-left><ArrowLeft class="size-3.5" /></template>
            {{ t('common.back') }}
          </SbButton>
          <h3 class="text-sm font-semibold text-text-primary">{{ t('troubleshoot.ai.cardTitle') }}</h3>
        </div>

        <LongOperation
          :label="t('troubleshoot.ai.thinking', { entity: selectedAiEntity?.name ?? 'Home Assistant AI' })"
          :status="aiJob.error.value ? 'error' : 'running'"
          :error="aiJob.error.value"
          :retryable="Boolean(aiJob.error.value)"
          :next-step="aiJob.error.value ? t('troubleshoot.ai.errorNextStep') : null"
          @retry="askHomeAssistantAi"
        />
      </template>

      <!-- Step 5: HA AI answer & validated suggestions -->
      <template v-else-if="step === 'ai_result' && aiResult">
        <div class="flex items-center justify-between gap-2">
          <SbButton variant="ghost" size="sm" @click="step = 'prompt'">
            <template #icon-left><ArrowLeft class="size-3.5" /></template>
            {{ t('common.back') }}
          </SbButton>
          <SbBadge tone="info" size="sm">{{ aiResult.entity_name }}</SbBadge>
        </div>

        <div data-ai-answer class="rounded-(--radius-card) border border-border bg-surface-secondary/40 p-3 text-sm whitespace-pre-line text-text-primary">
          {{ aiResult.answer }}
        </div>

        <p v-if="aiResult.skipped_suggestions_count > 0" data-ai-skipped-note class="text-xs text-text-secondary">
          {{ t('troubleshoot.ai.skippedNote', { count: aiResult.skipped_suggestions_count }) }}
        </p>

        <SbCard v-if="aiResult.suggestions.length > 0" padding="sm">
          <div class="space-y-2.5">
            <p class="text-xs font-semibold uppercase tracking-wider text-text-secondary">
              {{ t('troubleshoot.suggestedSettings') }}
            </p>
            <label
              v-for="chg in aiResult.suggestions"
              :key="changeKey(chg)"
              class="flex cursor-pointer items-start gap-2.5 rounded-md border border-border/70 p-2 text-sm hover:bg-surface-secondary/40"
            >
              <input
                type="checkbox"
                class="mt-1 size-4 accent-primary"
                :checked="selectedAiChangeKeys.includes(changeKey(chg))"
                @change="toggleKey(selectedAiChangeKeys, changeKey(chg))"
              />
              <div class="min-w-0 flex-1 space-y-0.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-medium text-text-primary">{{ chg.label }}</span>
                  <span class="font-mono text-xs text-text-secondary">
                    {{ formatSettingValue(chg.current) }} → {{ formatSettingValue(chg.proposed) }}
                  </span>
                  <SbBadge v-if="chg.requires_restart" tone="info" size="sm">
                    {{ t('troubleshoot.restartBadge') }}
                  </SbBadge>
                </div>
              </div>
            </label>
            <div class="flex flex-wrap justify-end gap-2">
              <SbButton variant="ghost" size="sm" data-ai-helped @click="model = false">
                {{ t('troubleshoot.ai.helped') }}
              </SbButton>
              <SbButton
                size="sm"
                :loading="applying"
                :disabled="selectedAiChangeKeys.length === 0"
                data-apply-ai-suggestions
                @click="applyAiSuggestions"
              >
                {{ t('troubleshoot.applySelected') }}
              </SbButton>
            </div>
          </div>
        </SbCard>

        <div v-else class="flex justify-end">
          <SbButton variant="outline" size="sm" data-ai-helped @click="model = false">
            {{ t('troubleshoot.ai.helped') }}
          </SbButton>
        </div>
      </template>
    </div>

    <template #footer>
      <div class="flex w-full flex-wrap items-center justify-between gap-2">
        <span class="flex items-center gap-1.5 text-xs text-text-secondary">
          <Stethoscope class="size-3.5" aria-hidden="true" />
          {{ context?.target?.name ?? '' }}
        </span>
        <SbButton variant="ghost" size="sm" data-escalate-bugreport @click="escalateToBugReport">
          <template #icon-left><Bug class="size-3.5" /></template>
          {{ t('troubleshoot.stillNotWorking') }}
        </SbButton>
      </div>
    </template>
  </SbDialog>
</template>
