<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Sparkles } from 'lucide-vue-next'
import type { EntityRef } from '@/api/assistant'
import { useAssistantStore } from '@/stores/assistant'
import { SbButton } from '@/kit'

const props = withDefaults(
  defineProps<{
    entity: EntityRef
    variant?: 'icon' | 'button'
    size?: 'xs' | 'sm'
    label?: string
    stopPropagation?: boolean
  }>(),
  { variant: 'icon', size: 'sm', label: undefined, stopPropagation: true },
)

const { t } = useI18n()

const resolvedLabel = computed(() => props.label || t('assistant.ask'))
const ariaLabel = computed(() =>
  props.entity.label ? `${resolvedLabel.value}: ${props.entity.label}` : resolvedLabel.value,
)

function onClick(e: MouseEvent) {
  if (props.stopPropagation) e.stopPropagation()
  void useAssistantStore().openForEntity(props.entity)
}
</script>

<template>
  <SbButton
    v-if="variant === 'button'"
    variant="outline"
    :size="size === 'xs' ? 'sm' : size"
    data-ask-ai
    :aria-label="ariaLabel"
    :title="ariaLabel"
    @click="onClick"
  >
    <template #icon-left><Sparkles class="size-3.5 text-primary-text" aria-hidden="true" /></template>
    {{ resolvedLabel }}
  </SbButton>

  <button
    v-else
    type="button"
    data-ask-ai
    :aria-label="ariaLabel"
    :title="ariaLabel"
    class="inline-flex shrink-0 cursor-pointer items-center justify-center rounded-full text-text-secondary transition-colors hover:bg-primary/10 hover:text-primary-text"
    :class="size === 'xs' ? 'size-7' : 'size-9'"
    @click="onClick"
  >
    <Sparkles :class="size === 'xs' ? 'size-3.5' : 'size-4'" aria-hidden="true" />
  </button>
</template>
