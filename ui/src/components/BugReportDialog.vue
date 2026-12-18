<script setup lang="ts">
import { openExternal } from '@/utils/safeUrl'
import { ApiError } from '@/api/client'
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useNotificationStore } from '@/stores/notifications'
import { SbDialog, SbButton } from '@/kit'
import { useGuidanceActions } from '@/composables/useGuidanceActions'
import { Bug, Github, Send, Copy, Download, ChevronDown, ChevronUp, Lightbulb } from 'lucide-vue-next'
import {
  getBugreport,
  submitBugreport,
  checkProxyAvailable,
  downloadBugreport,
  type BugreportData,
  type LikelyCause,
} from '@/api/diagnostics'

const GITHUB_NEW_ISSUE_BASE = 'https://github.com/trudenboy/sendspin-bt-bridge/issues/new'
const MAX_GITHUB_URL_LENGTH = 7500

const props = defineProps<{
  initialDescription?: string
  aiAnalysis?: string
  troubleshootSummary?: string
}>()

const model = defineModel<boolean>({ default: false })

const { t } = useI18n()
const notifications = useNotificationStore()
const { run: runGuidance } = useGuidanceActions()

const title = ref('')
const description = ref('')
const email = ref('')
const method = ref<'github' | 'copy' | 'proxy'>('github')

const report = ref<BugreportData | null>(null)
const loading = ref(false)
const submitting = ref(false)
const showPreview = ref(false)
const proxyAvailable = ref(false)

const titleError = ref('')
const descError = ref('')
const emailError = ref('')

const canSubmit = computed(() => title.value.length >= MIN_TITLE && description.value.length >= MIN_DESC)

const methods = computed(() => {
  const list: { id: 'github' | 'copy' | 'proxy'; label: string; icon: typeof Github }[] = [
    { id: 'github', label: t('bugreport.method.github'), icon: Github },
    { id: 'copy', label: t('bugreport.method.copy'), icon: Copy },
  ]
  if (proxyAvailable.value) {
    list.splice(1, 0, {
      id: 'proxy',
      label: t('bugreport.method.proxy'),
      icon: Send,
    })
  }
  return list
})

const loadError = ref(false)

async function load() {
  loading.value = true
  loadError.value = false
  try {
    const [reportData, proxyData] = await Promise.all([
      getBugreport(),
      checkProxyAvailable().catch(() => ({ available: false })),
    ])
    report.value = reportData
    proxyAvailable.value = proxyData.available
    if (!description.value) {
      if (props.initialDescription?.trim()) {
        description.value = props.initialDescription.trim()
      } else if (reportData.suggested_description) {
        description.value = reportData.suggested_description
      }
    }
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

watch(model, async (open) => {
  if (!open) return
  // Reset form
  title.value = ''
  description.value = ''
  email.value = ''
  titleError.value = ''
  descError.value = ''
  emailError.value = ''
  showPreview.value = false
  report.value = null
  method.value = 'github'
  await load()
}, { immediate: true })

const MIN_TITLE = 5
const MIN_DESC = 10
function checkTitle() {
  titleError.value = title.value.length < MIN_TITLE ? t('bugreport.errors.titleShort') : ''
}
function checkDesc() {
  descError.value = description.value.length < MIN_DESC ? t('bugreport.errors.descShort') : ''
}

function validate(): boolean {
  let valid = true
  titleError.value = ''
  descError.value = ''
  emailError.value = ''

  if (title.value.length < 5) {
    titleError.value = t('bugreport.errors.titleShort')
    valid = false
  }
  if (description.value.length < 10) {
    descError.value = t('bugreport.errors.descShort')
    valid = false
  }
  if (method.value === 'proxy' && !email.value.includes('@')) {
    emailError.value = t('bugreport.errors.emailInvalid')
    valid = false
  }
  return valid
}

async function onSubmit() {
  if (!validate()) return

  submitting.value = true
  try {
    if (method.value === 'github') {
      openGitHub()
    } else if (method.value === 'proxy') {
      await submitViaProxy()
    } else {
      await copyToClipboard()
    }
  } finally {
    submitting.value = false
  }
}

const likelyCauses = computed<LikelyCause[]>(() => report.value?.likely_causes ?? [])

async function tryLikelyCause(cause: LikelyCause) {
  await runGuidance({ key: cause.action_key, label: cause.title })
  model.value = false
}

function composeExtraSections(): string[] {
  const sections: string[] = []
  if (props.troubleshootSummary?.trim()) {
    sections.push(`### Troubleshooting steps\n\n${props.troubleshootSummary.trim()}`)
  }
  if (props.aiAnalysis?.trim()) {
    sections.push(`### AI analysis\n\n${props.aiAnalysis.trim()}`)
  }
  return sections
}

function composeFullDescription(): string {
  const parts = [description.value.trim(), ...composeExtraSections()]
  return parts.filter(Boolean).join('\n\n')
}

function buildGithubIssueUrl(desc: string, aiSection: string, diagMarkdown: string): string {
  const buildBody = (ai: string, diag: string) => {
    const parts = [desc]
    if (props.troubleshootSummary?.trim()) parts.push(`### Troubleshooting steps\n\n${props.troubleshootSummary.trim()}`)
    if (ai) parts.push(`### AI analysis\n\n${ai}`)
    if (diag) parts.push(`---\n\n${diag}`)
    return parts.filter(Boolean).join('\n\n')
  }

  let diag = diagMarkdown
  let ai = aiSection
  const makeUrl = (body: string) => {
    const params = new URLSearchParams({
      title: title.value,
      body,
      labels: 'bug',
    })
    return `${GITHUB_NEW_ISSUE_BASE}?${params}`
  }

  let url = makeUrl(buildBody(ai, diag))
  if (url.length <= MAX_GITHUB_URL_LENGTH) return url

  // Trim diagnostics markdown first so the operator's description survives intact.
  const suffix = '\n\n_(truncated for URL length — attach full diagnostics file)_'
  if (diag) {
    diag = ''
    url = makeUrl(buildBody(ai, diagMarkdown.slice(0, 600) + suffix))
    if (url.length <= MAX_GITHUB_URL_LENGTH) return url
    url = makeUrl(buildBody(ai, ''))
    if (url.length <= MAX_GITHUB_URL_LENGTH) return url
  }

  if (ai) {
    while (ai.length > 200 && url.length > MAX_GITHUB_URL_LENGTH) {
      ai = ai.slice(0, Math.floor(ai.length * 0.7))
      url = makeUrl(buildBody(ai + suffix, ''))
    }
    if (url.length > MAX_GITHUB_URL_LENGTH) {
      url = makeUrl(buildBody('', ''))
    }
  }
  return url
}

function openGitHub() {
  const url = buildGithubIssueUrl(
    description.value.trim(),
    props.aiAnalysis?.trim() ?? '',
    report.value?.markdown_short ?? '',
  )
  window.open(url, '_blank')
  model.value = false
}

async function submitViaProxy() {
  try {
    const result = await submitBugreport({
      title: title.value,
      description: composeFullDescription(),
      email: email.value,
      diagnostics_text: report.value?.text_full,
    })
    notifications.success(t('bugreport.submitted'))
    openExternal(result.issue_url)
    model.value = false
  } catch (e) {
    notifications.error(e instanceof ApiError ? e.message : t('bugreport.submitFailed'))
  }
}

async function copyToClipboard() {
  const fullDesc = composeFullDescription()
  const text = report.value?.text_full
    ? `# ${title.value}\n\n${fullDesc}\n\n---\n\n${report.value.text_full}`
    : `# ${title.value}\n\n${fullDesc}`
  try {
    await navigator.clipboard.writeText(text)
    notifications.success(t('bugreport.copied'))
    model.value = false
  } catch {
    notifications.error(t('bugreport.copyFailed'))
  }
}

function onDownload() {
  downloadBugreport()
}
</script>

<template>
  <SbDialog v-model="model" :title="t('bugreport.title')" width="max-w-xl">
    <div class="space-y-4">
      <!-- Likely causes / Try this first -->
      <div
        v-if="likelyCauses.length > 0"
        data-likely-causes
        class="space-y-2 rounded-lg border border-warning/30 bg-warning/10 p-3 text-sm"
      >
        <div class="flex items-center gap-2 font-medium text-text-primary">
          <Lightbulb class="size-4 shrink-0 text-warning-text" aria-hidden="true" />
          <span>{{ t('bugreport.likelyCausesTitle') }}</span>
        </div>
        <div
          v-for="cause in likelyCauses"
          :key="cause.code"
          class="flex flex-wrap items-start justify-between gap-2 rounded-md border border-border/60 bg-surface-card p-2.5"
        >
          <div class="min-w-0 flex-1 space-y-0.5">
            <p class="font-medium text-text-primary">{{ cause.title }}</p>
            <p class="text-xs text-text-secondary">{{ cause.hint }}</p>
          </div>
          <SbButton size="sm" variant="outline" @click="tryLikelyCause(cause)">
            {{ t('bugreport.tryThisFirst') }}
          </SbButton>
        </div>
      </div>

      <!-- Attached AI analysis preview -->
      <div
        v-if="aiAnalysis"
        data-ai-analysis-badge
        class="rounded-lg border border-primary/25 bg-primary/5 px-3 py-2 text-xs text-text-secondary"
      >
        {{ t('bugreport.aiAttached') }}
      </div>

      <!-- Title -->
      <div>
        <label class="mb-1 block text-sm font-medium text-text-primary">
          {{ t('bugreport.fields.title') }}
        </label>
        <input
          v-model="title"
          type="text"
          class="w-full rounded-lg border border-border bg-surface-primary px-3 py-2 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary"
          :placeholder="t('bugreport.fields.titlePlaceholder')"
          maxlength="200"
          @blur="checkTitle"
        />
        <p v-if="titleError" class="mt-1 text-xs text-error" role="alert">{{ titleError }}</p>
        <p v-else class="mt-1 text-xs text-text-secondary">{{ t('bugreport.hints.min', { n: MIN_TITLE }) }}</p>
      </div>

      <!-- Description -->
      <div>
        <label class="mb-1 block text-sm font-medium text-text-primary">
          {{ t('bugreport.fields.description') }}
        </label>
        <textarea
          v-model="description"
          rows="4"
          class="w-full rounded-lg border border-border bg-surface-primary px-3 py-2 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary"
          :placeholder="t('bugreport.fields.descPlaceholder')"
          maxlength="5000"
          @blur="checkDesc"
        />
        <p v-if="descError" class="mt-1 text-xs text-error" role="alert">{{ descError }}</p>
        <p v-else class="mt-1 text-xs text-text-secondary">{{ t('bugreport.hints.min', { n: MIN_DESC }) }}</p>
      </div>

      <!-- Email (for proxy method) -->
      <div v-if="method === 'proxy'">
        <label class="mb-1 block text-sm font-medium text-text-primary">
          {{ t('bugreport.fields.email') }}
        </label>
        <input
          v-model="email"
          type="email"
          class="w-full rounded-lg border border-border bg-surface-primary px-3 py-2 text-sm text-text-primary placeholder:text-text-secondary focus:border-primary"
          placeholder="your@email.com"
        />
        <p v-if="emailError" class="mt-1 text-xs text-error">{{ emailError }}</p>
      </div>

      <!-- Diagnostics preview -->
      <div v-if="report">
        <button
          type="button"
          class="flex w-full items-center gap-1 text-sm text-text-secondary hover:text-text-primary"
          @click="showPreview = !showPreview"
        >
          <component :is="showPreview ? ChevronUp : ChevronDown" class="h-4 w-4" />
          {{ t('bugreport.diagnosticsPreview') }}
          <span class="text-xs text-text-secondary">({{ t('bugreport.autoAttached') }})</span>
        </button>
        <div
          v-if="showPreview"
          class="mt-2 max-h-48 overflow-auto rounded-lg bg-surface-secondary p-3 font-mono text-xs text-text-secondary"
        >
          <pre class="whitespace-pre-wrap">{{ report.text_full?.slice(0, 3000) }}</pre>
        </div>
      </div>

      <div v-if="loadError" data-load-error role="alert" class="flex flex-wrap items-center gap-2 rounded-lg bg-error/10 p-3 text-sm text-error">
        <span class="flex-1">{{ t('bugreport.loadFailed') }}</span>
        <SbButton size="sm" variant="outline" @click="load">{{ t('settings.retry') }}</SbButton>
      </div>

      <!-- Loading state -->
      <div v-if="loading" class="py-4 text-center text-sm text-text-secondary">
        {{ t('bugreport.loadingDiagnostics') }}
      </div>
    </div>

    <template #footer>
      <div class="flex flex-wrap items-center gap-2">
        <!-- Method selector -->
        <div class="flex rounded-lg border border-border">
          <button
            v-for="m in methods"
            :key="m.id"
            type="button"
            class="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors first:rounded-l-lg last:rounded-r-lg"
            :class="
              method === m.id
                ? 'bg-primary-fill text-on-primary'
                : 'text-text-secondary hover:bg-surface-secondary'
            "
            @click="method = m.id"
          >
            <component :is="m.icon" class="h-3.5 w-3.5" />
            {{ m.label }}
          </button>
        </div>

        <div class="flex-1" />

        <SbButton variant="ghost" size="sm" @click="onDownload">
          <template #icon-left>
            <Download class="h-3.5 w-3.5" />
          </template>
          {{ t('bugreport.download') }}
        </SbButton>

        <SbButton
          size="sm"
          :loading="submitting"
          :disabled="!canSubmit || loading"
          @click="onSubmit"
        >
          <template #icon-left>
            <Bug class="h-3.5 w-3.5" />
          </template>
          {{ t(`bugreport.submitBy.${method}`) }}
        </SbButton>
      </div>
    </template>
  </SbDialog>
</template>
