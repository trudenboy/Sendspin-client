<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronUp,
  ClipboardCopy,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  X,
} from 'lucide-vue-next'
import { SbBadge, SbButton, SbDrawer, SbSpinner } from '@/kit'
import { useAssistantStore } from '@/stores/assistant'
import { useNotificationStore } from '@/stores/notifications'
import { copyToClipboard } from '@/utils/clipboard'

const { t, te } = useI18n()
const assistant = useAssistantStore()
const notifications = useNotificationStore()

const draft = ref('')
const showContext = ref(false)
const copiedPrompt = ref(false)
const messagesPane = ref<HTMLElement | null>(null)

const quickPromptIds = computed<string[]>(() => {
  const ids = assistant.primarySummary?.quick_prompt_ids
  return ids?.length ? ids : ['inspect']
})

const haEntities = computed(() => (assistant.status?.provider === 'ha' ? assistant.status.ha.ha_entities : []))
const openaiModel = computed(() =>
  assistant.status?.provider === 'openai_compatible' ? assistant.status.openai_compatible?.model || '' : '',
)
const promptOnly = computed(() => assistant.status?.provider === 'prompt_only')

function chipLabel(id: string): string {
  const key = `assistant.quickPrompts.${id}`
  return te(key) ? t(key) : id
}

function submitQuickPrompt(id: string) {
  if (id === 'inspect') {
    void assistant.send('', 'inspect')
    return
  }
  const key = `assistant.quickPromptText.${id}`
  const text = te(key) ? t(key) : chipLabel(id)
  void assistant.send(text, 'chat')
}

async function submitDraft() {
  const text = draft.value.trim()
  if (!text || assistant.streaming) return
  draft.value = ''
  await assistant.send(text, 'chat')
}

function onComposerKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    void submitDraft()
  }
}

async function copyExportPrompt() {
  if (!assistant.exportPrompt) return
  const ok = await copyToClipboard(assistant.exportPrompt)
  if (ok) {
    copiedPrompt.value = true
    notifications.success(t('assistant.promptCopied'))
    setTimeout(() => {
      copiedPrompt.value = false
    }, 2000)
  }
}

function retryLast() {
  const lastUser = [...assistant.messages].reverse().find((m) => m.role === 'user')
  if (!lastUser) {
    void assistant.send('', 'inspect')
    return
  }
  const isInspect = lastUser.content === t('assistant.quickPrompts.inspect')
  void assistant.send(isInspect ? '' : lastUser.content, isInspect ? 'inspect' : 'chat')
}

watch(
  () => [assistant.messages.length, assistant.streamingText],
  async () => {
    await nextTick()
    if (messagesPane.value) {
      messagesPane.value.scrollTop = messagesPane.value.scrollHeight
    }
  },
)
</script>

<template>
  <SbDrawer
    :model-value="assistant.open"
    width="max-w-xl"
    side="right"
    @update:model-value="(val: unknown) => { assistant.open = Boolean(val) }"
  >
    <template #header>
      <div class="flex min-w-0 flex-1 items-center gap-2.5">
        <span class="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/12 text-primary-text">
          <Sparkles class="size-4" aria-hidden="true" />
        </span>
        <div class="min-w-0 flex-1">
          <h2 class="truncate text-base font-semibold text-text-primary">{{ t('assistant.title') }}</h2>
          <p class="truncate text-xs text-text-secondary">{{ t('assistant.subtitle') }}</p>
        </div>
        <select
          v-if="haEntities.length > 1"
          v-model="assistant.selectedAgentId"
          :aria-label="t('assistant.agentLabel')"
          class="h-8 max-w-44 truncate rounded-(--radius-input) border border-border-strong bg-surface-card px-2 text-xs text-text-primary focus:border-primary"
        >
          <option v-for="ent in haEntities" :key="ent.entity_id" :value="ent.entity_id">
            {{ ent.name }}
          </option>
        </select>
        <SbBadge v-else-if="openaiModel" variant="neutral" size="sm" data-testid="assistant-model-badge">
          {{ openaiModel }}
        </SbBadge>
        <SbButton
          variant="ghost"
          size="sm"
          icon
          :title="t('assistant.newChat')"
          :aria-label="t('assistant.newChat')"
          @click="assistant.resetSession()"
        >
          <RotateCcw class="size-4" aria-hidden="true" />
        </SbButton>
      </div>
    </template>

    <div class="flex h-full flex-col gap-4">
      <!-- Attached entity pills + collapsible context inspector -->
      <div class="rounded-(--radius-card) border border-border bg-surface-secondary/35 p-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
            <span
              v-for="(ent, idx) in assistant.entities"
              :key="`${ent.kind}:${ent.id}`"
              data-testid="assistant-entity-pill"
              class="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border bg-surface-card px-2.5 py-1 text-xs text-text-primary"
            >
              <span class="truncate font-medium">
                {{ assistant.entitySummaries[idx]?.title || ent.label || ent.id }}
              </span>
              <SbBadge v-if="assistant.entitySummaries[idx]?.status_badge" variant="neutral" size="sm">
                {{ assistant.entitySummaries[idx]?.status_badge }}
              </SbBadge>
              <button
                v-if="assistant.entities.length > 1"
                type="button"
                class="cursor-pointer rounded-full p-0.5 text-text-secondary hover:bg-surface-secondary hover:text-text-primary"
                :aria-label="t('assistant.detachEntity')"
                @click="assistant.detachEntity(idx)"
              >
                <X class="size-3" aria-hidden="true" />
              </button>
            </span>
          </div>

          <div class="flex shrink-0 items-center gap-1">
            <button
              type="button"
              data-testid="assistant-toggle-context"
              class="inline-flex cursor-pointer items-center gap-1 rounded px-2 py-1 text-xs font-medium text-text-secondary hover:bg-surface-card hover:text-text-primary"
              @click="showContext = !showContext"
            >
              {{ showContext ? t('assistant.hideContext') : t('assistant.viewContext') }}
              <ChevronUp v-if="showContext" class="size-3.5" aria-hidden="true" />
              <ChevronDown v-else class="size-3.5" aria-hidden="true" />
            </button>
            <SbButton
              variant="outline"
              size="sm"
              data-testid="assistant-copy-prompt"
              :disabled="!assistant.exportPrompt"
              @click="copyExportPrompt"
            >
              <Check v-if="copiedPrompt" class="size-3.5 text-success" aria-hidden="true" />
              <ClipboardCopy v-else class="size-3.5" aria-hidden="true" />
              {{ copiedPrompt ? t('assistant.copiedBtn') : t('assistant.copyPrompt') }}
            </SbButton>
          </div>
        </div>

        <div v-if="assistant.loadingContext" class="mt-2 flex items-center gap-2 text-xs text-text-secondary">
          <SbSpinner size="sm" :label="t('common.loading')" />
          <span>{{ t('assistant.loadingContext') }}</span>
        </div>

        <pre
          v-if="showContext && assistant.contextMarkdown"
          data-testid="assistant-context-preview"
          class="mt-2.5 max-h-48 overflow-auto rounded-(--radius-input) border border-border bg-code-bg p-2.5 font-mono text-[11px] whitespace-pre-wrap break-all text-code-text"
        >{{ assistant.contextMarkdown }}</pre>
      </div>

      <!-- Prompt-only notice when no Home Assistant AI provider is available -->
      <div
        v-if="promptOnly"
        data-testid="assistant-prompt-only-banner"
        class="rounded-(--radius-card) border border-info/35 bg-info/8 p-3 text-xs text-text-secondary"
      >
        <p class="font-medium text-text-primary">{{ t('assistant.promptOnlyTitle') }}</p>
        <p class="mt-1">{{ t('assistant.promptOnlyHint') }}</p>
      </div>

      <!-- Quick prompt chips -->
      <div v-if="!promptOnly && assistant.messages.length === 0" class="space-y-2">
        <p class="text-xs font-medium tracking-wide text-text-secondary uppercase">
          {{ t('assistant.quickStart') }}
        </p>
        <div class="flex flex-wrap gap-2">
          <button
            v-for="pid in quickPromptIds"
            :key="pid"
            type="button"
            data-testid="assistant-quick-chip"
            :disabled="assistant.streaming"
            class="cursor-pointer rounded-(--radius-button) border border-border bg-surface-card px-3 py-1.5 text-left text-xs font-medium text-text-primary transition-colors hover:border-primary hover:bg-primary/8 disabled:opacity-50"
            @click="submitQuickPrompt(pid)"
          >
            {{ chipLabel(pid) }}
          </button>
        </div>
      </div>

      <!-- Conversation stream -->
      <div ref="messagesPane" class="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
        <div
          v-for="msg in assistant.messages"
          :key="msg.id"
          :data-message-role="msg.role"
          class="rounded-(--radius-card) px-3.5 py-2.5 text-sm whitespace-pre-wrap break-words"
          :class="
            msg.role === 'user'
              ? 'ml-8 bg-primary/12 text-text-primary'
              : 'mr-4 border border-border bg-surface-secondary/35 text-text-primary'
          "
        >
          <div v-if="msg.toolCalls?.length" class="mb-2 flex flex-wrap items-center gap-1.5" data-testid="assistant-msg-tools">
            <span class="text-[11px] font-medium text-text-secondary">{{ t('assistant.toolCalls') }}:</span>
            <SbBadge
              v-for="(tc, idx) in msg.toolCalls"
              :key="`${tc.name}-${idx}`"
              :variant="tc.status === 'error' ? 'warning' : 'neutral'"
              size="sm"
            >
              {{ tc.name }}
            </SbBadge>
          </div>
          {{ msg.content }}
        </div>

        <div
          v-if="assistant.streaming && (assistant.streamingText || assistant.activeTools.length)"
          data-testid="assistant-streaming-live"
          class="mr-4 space-y-2 rounded-(--radius-card) border border-border bg-surface-secondary/35 px-3.5 py-2.5 text-sm whitespace-pre-wrap break-words text-text-primary"
        >
          <div v-if="assistant.activeTools.length" class="flex flex-wrap items-center gap-1.5">
            <span class="text-[11px] font-medium text-text-secondary">{{ t('assistant.toolCalls') }}:</span>
            <SbBadge
              v-for="(tc, idx) in assistant.activeTools"
              :key="`${tc.name}-${idx}`"
              :variant="tc.status === 'running' ? 'info' : tc.status === 'error' ? 'warning' : 'neutral'"
              size="sm"
            >
              {{ tc.name }}
            </SbBadge>
          </div>
          <p v-if="assistant.streamingText">{{ assistant.streamingText }}</p>
        </div>

        <div
          v-if="assistant.streaming && !assistant.streamingText"
          data-testid="assistant-streaming"
          class="mr-4 flex items-center gap-2 rounded-(--radius-card) border border-border bg-surface-secondary/35 px-3.5 py-2.5 text-xs text-text-secondary"
        >
          <SbSpinner size="sm" :label="t('assistant.thinking')" />
          <span>{{ assistant.streamingPhase === 'context' ? t('assistant.collectingContext') : t('assistant.thinking') }}</span>
        </div>

        <div
          v-if="assistant.error"
          data-testid="assistant-error"
          role="alert"
          class="rounded-(--radius-card) border border-error/40 bg-error/8 p-3 text-xs text-text-primary"
        >
          <div class="flex items-start gap-2">
            <AlertCircle class="mt-0.5 size-4 shrink-0 text-error" aria-hidden="true" />
            <div class="min-w-0 flex-1">
              <p class="font-medium text-error">{{ assistant.error }}</p>
              <div class="mt-2 flex flex-wrap gap-2">
                <SbButton variant="outline" size="sm" @click="retryLast">{{ t('assistant.retry') }}</SbButton>
                <SbButton variant="outline" size="sm" :disabled="!assistant.exportPrompt" @click="copyExportPrompt">
                  {{ t('assistant.copyPrompt') }}
                </SbButton>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="flex items-end gap-2">
        <textarea
          v-model="draft"
          rows="2"
          :disabled="promptOnly || assistant.streaming"
          :placeholder="promptOnly ? t('assistant.promptOnlyPlaceholder') : t('assistant.inputPlaceholder')"
          :aria-label="t('assistant.inputPlaceholder')"
          class="min-h-10 flex-1 resize-none rounded-(--radius-input) border border-border-strong bg-surface-card px-3 py-2 text-sm text-text-primary placeholder:text-text-disabled focus:border-primary disabled:opacity-50"
          @keydown="onComposerKeydown"
        />
        <SbButton
          v-if="assistant.streaming"
          variant="outline"
          size="sm"
          :title="t('assistant.stop')"
          @click="assistant.stopStreaming()"
        >
          <Square class="size-3.5" aria-hidden="true" />
          {{ t('assistant.stop') }}
        </SbButton>
        <SbButton
          v-else
          variant="primary"
          size="sm"
          :disabled="promptOnly || !draft.trim()"
          @click="submitDraft"
        >
          <Send class="size-3.5" aria-hidden="true" />
          {{ t('assistant.send') }}
        </SbButton>
      </div>
    </template>
  </SbDrawer>
</template>
