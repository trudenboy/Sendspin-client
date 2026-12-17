<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useDiagnosticsStore } from '@/stores/diagnostics'
import { SbButton, SbTabs } from '@/kit'
import { Bug, Stethoscope } from 'lucide-vue-next'
import HealthSummary from '@/components/diagnostics/HealthSummary.vue'
import EventTimeline from '@/components/diagnostics/EventTimeline.vue'
import RecoveryPanel from '@/components/diagnostics/RecoveryPanel.vue'
import LogsViewer from '@/components/diagnostics/LogsViewer.vue'
import SystemPanel from '@/components/diagnostics/SystemPanel.vue'
import BugReportDialog from '@/components/BugReportDialog.vue'
import AskAiButton from '@/components/assistant/AskAiButton.vue'
import TroubleshootDialog, { type TroubleshootReportPayload } from '@/components/diagnostics/TroubleshootDialog.vue'

const { t } = useI18n()
const diagnostics = useDiagnosticsStore()
const route = useRoute()
const queryTab = String(route.query.tab ?? '')
const activeTab = ref(['overview', 'logs', 'system'].includes(queryTab) ? queryTab : 'overview')
const bugReportOpen = ref(false)
const troubleshootOpen = ref(false)
const reportPrefill = ref<TroubleshootReportPayload>({})

function openBugReportFresh() {
  reportPrefill.value = {}
  bugReportOpen.value = true
}

function handleTroubleshootReport(payload: TroubleshootReportPayload) {
  reportPrefill.value = payload
  bugReportOpen.value = true
}

// Overview answers "is everything fine, and if not, what happened"; the
// log and the machine details are one step further.
const tabs = computed(() => [
  { id: 'overview', label: t('diagnostics.tabs.overview') },
  { id: 'logs', label: t('diagnostics.tabs.logs') },
  { id: 'system', label: t('diagnostics.tabs.system') },
])

onMounted(async () => {
  await diagnostics.fetchDiagnostics()
  await diagnostics.fetchRecovery()
})
</script>

<template>
  <div>
    <div class="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold tracking-tight text-text-primary">{{ t('nav.diagnostics') }}</h1>
      <div class="flex flex-wrap items-center gap-2">
        <AskAiButton :entity="{ kind: 'issue', id: 'overview', label: t('nav.diagnostics') }" variant="button" size="sm" />
        <SbButton variant="outline" size="sm" data-open-troubleshoot @click="troubleshootOpen = true">
          <template #icon-left><Stethoscope class="size-4" aria-hidden="true" /></template>
          {{ t('troubleshoot.openButton') }}
        </SbButton>
        <SbButton variant="outline" size="sm" @click="openBugReportFresh">
          <template #icon-left><Bug class="size-4" aria-hidden="true" /></template>
          {{ t('bugreport.fileReport') }}
        </SbButton>
      </div>
    </div>

    <SbTabs v-model="activeTab" :tabs="tabs">
      <template #overview>
        <div class="space-y-6 pt-4">
          <HealthSummary />
          <RecoveryPanel />
          <EventTimeline />
        </div>
      </template>
      <template #logs>
        <div class="pt-4"><LogsViewer /></div>
      </template>
      <template #system>
        <div class="pt-4"><SystemPanel /></div>
      </template>
    </SbTabs>

    <TroubleshootDialog v-model="troubleshootOpen" @report="handleTroubleshootReport" />
    <BugReportDialog
      v-model="bugReportOpen"
      :initial-description="reportPrefill.description"
      :ai-analysis="reportPrefill.aiAnalysis"
      :troubleshoot-summary="reportPrefill.troubleshootSummary"
    />
  </div>
</template>
