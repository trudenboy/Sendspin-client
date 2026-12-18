import { describe, it, expect, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import en from '@/i18n/locales/en.json'
import AskAiButton from '@/components/assistant/AskAiButton.vue'
import { useBridgeStore } from '@/stores/bridge'
import { useConfigStore } from '@/stores/config'
import { makeStatus } from '../../fixtures/status'

function mountButton() {
  return mount(AskAiButton, {
    props: { entity: { kind: 'bridge', id: 'self', label: 'Kitchen Bridge' } },
    global: { plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })] },
  })
}

describe('AskAiButton', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('is hidden by default when AI_ENABLED is false', () => {
    useBridgeStore().snapshot = makeStatus([])
    const w = mountButton()
    expect(w.find('[data-ask-ai]').exists()).toBe(false)
  })

  it('renders when bridge.ai_enabled is true or saved config has AI_ENABLED true', async () => {
    const bridge = useBridgeStore()
    const status = makeStatus([])
    status.bridge.ai_enabled = true
    bridge.snapshot = status

    const wFromBridge = mountButton()
    expect(wFromBridge.find('[data-ask-ai]').exists()).toBe(true)

    setActivePinia(createPinia())
    const cfg = useConfigStore()
    cfg.originalConfig = { AI_ENABLED: true } as never
    const wFromConfig = mountButton()
    expect(wFromConfig.find('[data-ask-ai]').exists()).toBe(true)
  })
})
