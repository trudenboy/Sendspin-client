<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RotateCcw, SlidersHorizontal, Volume2, VolumeX } from 'lucide-vue-next'
import { setLatency } from '@/api/devices'
import { setMute } from '@/api/playback'
import { ApiError } from '@/api/client'
import { SbBadge, SbButton, SbDrawer } from '@/kit'
import DelayLiveTuner from '@/components/devices/DelayLiveTuner.vue'
import { evaluateCalibrationReadiness } from '@/utils/calibrationReadiness'
import { speakerName } from '@/utils/speakerName'
import { useNotificationStore } from '@/stores/notifications'
import type { Device } from '@/api/types'

const props = defineProps<{
  modelValue: boolean
  groupName: string
  devices: Device[]
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

const { t } = useI18n()
const notifications = useNotificationStore()

const baselineById = ref<Record<string, number>>({})
const revertGeneration = ref(0)
const mutingId = ref<string | null>(null)
const revertingAll = ref(false)

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    const snapshot: Record<string, number> = {}
    for (const d of props.devices) {
      snapshot[d.id] = Math.round(d.audio.static_delay_ms)
    }
    baselineById.value = snapshot
    revertGeneration.value += 1
  },
  { immediate: true },
)

const dirtyDevices = computed(() =>
  props.devices.filter((d) => {
    const base = baselineById.value[d.id]
    return base !== undefined && Math.round(d.audio.static_delay_ms) !== base
  }),
)

async function toggleMute(device: Device) {
  mutingId.value = device.id
  try {
    await setMute(device.id, !device.audio.muted)
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : t('common.error'))
  } finally {
    mutingId.value = null
  }
}

async function revertAll() {
  if (!dirtyDevices.value.length) return
  revertingAll.value = true
  try {
    await Promise.all(
      dirtyDevices.value.map((d) =>
        setLatency(d.id, baselineById.value[d.id]!, {
          field: 'static_delay_ms',
          source: 'manual',
        }),
      ),
    )
    revertGeneration.value += 1
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : t('common.error'))
  } finally {
    revertingAll.value = false
  }
}
</script>

<template>
  <SbDrawer
    :model-value="modelValue"
    width="max-w-xl"
    side="right"
    @update:model-value="(val: unknown) => emit('update:modelValue', Boolean(val))"
  >
    <template #header>
      <div class="flex min-w-0 flex-1 items-center gap-2.5">
        <span class="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/12 text-primary-text">
          <SlidersHorizontal class="size-4" aria-hidden="true" />
        </span>
        <div class="min-w-0 flex-1">
          <h2 class="truncate text-base font-semibold text-text-primary">{{ t('ma.groups.tuneDrawer.title') }}</h2>
          <p class="truncate text-xs text-text-secondary">{{ groupName }}</p>
        </div>
      </div>
    </template>

    <div class="flex h-full flex-col gap-4">
      <p class="rounded-(--radius-card) border border-border bg-surface-secondary/35 px-3 py-2 text-xs text-text-secondary">
        {{ t('ma.groups.tuneDrawer.legend') }}
      </p>

      <div class="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
        <div
          v-for="device in devices"
          :key="`${device.id}-${revertGeneration}`"
          data-testid="group-tune-device"
          class="rounded-(--radius-card) border border-border bg-surface-card p-3"
        >
          <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div class="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
              <span class="truncate text-sm font-medium text-text-primary">
                {{ speakerName(device.name, device.id) }}
              </span>
              <SbBadge v-if="device.bluetooth?.codec_name" variant="neutral" size="sm">
                {{ device.bluetooth.codec_name.toUpperCase() }}
              </SbBadge>
              <SbBadge
                v-if="evaluateCalibrationReadiness(device).tone !== 'success'"
                :tone="evaluateCalibrationReadiness(device).tone"
                size="sm"
              >
                {{ t(`timing.readiness.status.${evaluateCalibrationReadiness(device).tone}`) }}
              </SbBadge>
            </div>
            <SbButton
              variant="outline"
              size="xs"
              :loading="mutingId === device.id"
              data-testid="group-tune-mute"
              @click="toggleMute(device)"
            >
              <VolumeX v-if="device.audio.muted" class="size-3.5" aria-hidden="true" />
              <Volume2 v-else class="size-3.5" aria-hidden="true" />
              {{ device.audio.muted ? t('ma.groups.tuneDrawer.unmute') : t('ma.groups.tuneDrawer.mute') }}
            </SbButton>
          </div>

          <DelayLiveTuner
            :device-id="device.id"
            :delay-ms="device.audio.static_delay_ms"
            :disabled="Boolean(device.timing.playout?.measurement_mode)"
            :playing="device.playback.playing"
            compact
          />
        </div>
      </div>

      <div v-if="dirtyDevices.length" class="border-t border-border pt-3">
        <SbButton
          variant="outline"
          size="sm"
          :loading="revertingAll"
          data-testid="group-tune-revert-all"
          @click="revertAll"
        >
          <RotateCcw class="size-3.5" aria-hidden="true" />
          {{ t('ma.groups.tuneDrawer.revertAll') }}
        </SbButton>
      </div>
    </div>
  </SbDrawer>
</template>
