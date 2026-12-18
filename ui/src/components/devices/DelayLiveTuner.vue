<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RotateCcw } from 'lucide-vue-next'
import { setLatency } from '@/api/devices'
import { ApiError } from '@/api/client'
import { SbButton } from '@/kit'
import { useNotificationStore } from '@/stores/notifications'

const props = withDefaults(
  defineProps<{
    deviceId: string
    delayMs: number
    disabled?: boolean
    playing?: boolean
    compact?: boolean
  }>(),
  {
    disabled: false,
    playing: false,
    compact: false,
  },
)

const emit = defineEmits<{
  changed: [value: number]
}>()

const { t } = useI18n()
const notifications = useNotificationStore()

function clampDelay(val: number): number {
  return Math.max(0, Math.min(5000, Math.round(val)))
}

const baselineMs = ref(clampDelay(props.delayMs))
const localMs = ref(clampDelay(props.delayMs))
const windowCenter = ref(clampDelay(props.delayMs))
const dragging = ref(false)
const hasAdjusted = ref(false)

let previewTimer: ReturnType<typeof setTimeout> | null = null
let pendingPreviewVal: number | null = null

function clearPreviewTimer() {
  if (previewTimer !== null) {
    clearTimeout(previewTimer)
    previewTimer = null
  }
  pendingPreviewVal = null
}

onBeforeUnmount(clearPreviewTimer)

watch(
  () => props.delayMs,
  (next) => {
    const rounded = clampDelay(next)
    if (!dragging.value) {
      localMs.value = rounded
      if (!hasAdjusted.value) {
        baselineMs.value = rounded
        windowCenter.value = rounded
      }
    }
  },
)

const sliderMin = computed(() => Math.max(0, windowCenter.value - 250))
const sliderMax = computed(() => Math.min(5000, windowCenter.value + 250))
const nudgeSteps = computed(() => (props.compact ? [-10, -5, 5, 10] : [-50, -10, -5, -1, 1, 5, 10, 50]))
const canRevert = computed(() => localMs.value !== baselineMs.value)

function recenterIfNeeded(val: number) {
  if (val <= sliderMin.value + 25 || val >= sliderMax.value - 25) {
    windowCenter.value = val
  }
}

async function sendDelay(val: number, preview: boolean) {
  try {
    await setLatency(props.deviceId, val, {
      field: 'static_delay_ms',
      source: 'manual',
      ...(preview ? { preview: true } : {}),
    })
    if (!preview) emit('changed', val)
  } catch (e) {
    if (!preview) {
      notifications.error(e instanceof ApiError ? e.message : t('common.error'))
    }
  }
}

function onSliderInput(event: Event) {
  if (props.disabled) return
  const target = event.target as HTMLInputElement
  const next = clampDelay(Number(target.value))
  dragging.value = true
  hasAdjusted.value = next !== baselineMs.value
  localMs.value = next
  pendingPreviewVal = next
  if (previewTimer === null) {
    previewTimer = setTimeout(() => {
      previewTimer = null
      if (pendingPreviewVal !== null) {
        const val = pendingPreviewVal
        pendingPreviewVal = null
        void sendDelay(val, true)
      }
    }, 160)
  }
}

function onSliderChange(event: Event) {
  if (props.disabled) return
  const target = event.target as HTMLInputElement
  const next = clampDelay(Number(target.value))
  clearPreviewTimer()
  dragging.value = false
  localMs.value = next
  hasAdjusted.value = next !== baselineMs.value
  recenterIfNeeded(next)
  void sendDelay(next, false)
}

function nudge(delta: number) {
  if (props.disabled) return
  clearPreviewTimer()
  const next = clampDelay(localMs.value + delta)
  if (next === localMs.value) return
  localMs.value = next
  hasAdjusted.value = next !== baselineMs.value
  recenterIfNeeded(next)
  void sendDelay(next, false)
}

function revert() {
  if (props.disabled) return
  clearPreviewTimer()
  const orig = baselineMs.value
  localMs.value = orig
  windowCenter.value = orig
  hasAdjusted.value = false
  void sendDelay(orig, false)
}
</script>

<template>
  <div
    data-testid="delay-live-tuner"
    :class="compact ? 'space-y-2' : 'space-y-2.5 py-2.5'"
  >
    <div class="flex items-center justify-between gap-2">
      <span class="text-xs font-medium text-text-secondary">
        {{ t('timing.liveTuner.title') }}
      </span>
      <div class="flex items-center gap-2">
        <span data-testid="delay-live-value" class="text-xs font-semibold tabular-nums text-text-primary">
          {{ localMs }} ms
        </span>
        <SbButton
          v-if="canRevert"
          variant="ghost"
          size="xs"
          :disabled="disabled"
          data-testid="delay-revert-btn"
          @click="revert"
        >
          <RotateCcw class="size-3" aria-hidden="true" />
          {{ t('timing.liveTuner.revert', { ms: baselineMs }) }}
        </SbButton>
      </div>
    </div>

    <div class="flex items-center gap-2">
      <span class="w-11 shrink-0 text-[11px] tabular-nums text-text-tertiary">{{ sliderMin }}</span>
      <input
        type="range"
        :min="sliderMin"
        :max="sliderMax"
        step="1"
        :value="localMs"
        :disabled="disabled"
        :aria-label="t('timing.liveTuner.sliderLabel')"
        data-testid="delay-zoom-slider"
        class="h-2 min-w-0 flex-1 cursor-pointer accent-primary disabled:cursor-not-allowed disabled:opacity-50"
        @input="onSliderInput"
        @change="onSliderChange"
      />
      <span class="w-11 shrink-0 text-right text-[11px] tabular-nums text-text-tertiary">{{ sliderMax }}</span>
    </div>

    <div class="flex flex-wrap items-center justify-center gap-1.5">
      <SbButton
        v-for="step in nudgeSteps"
        :key="step"
        variant="outline"
        size="xs"
        :disabled="disabled"
        data-testid="delay-nudge-btn"
        :data-step="step"
        @click="nudge(step)"
      >
        {{ step > 0 ? `+${step}` : step }}
      </SbButton>
    </div>

    <p v-if="!compact" data-testid="delay-direction-hint" class="text-[11px] text-text-secondary">
      {{ t('timing.liveTuner.directionHint') }}
    </p>
    <p v-if="!compact && !playing" data-testid="delay-not-playing-hint" class="text-[11px] text-text-tertiary">
      {{ t('timing.liveTuner.playMusicHint') }}
    </p>
  </div>
</template>
