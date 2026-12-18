import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import BugReportDialog from '@/components/BugReportDialog.vue'
import en from '@/i18n/locales/en.json'

const api = vi.hoisted(() => ({
  getBugreport: vi.fn(), checkProxyAvailable: vi.fn(), submitBugreport: vi.fn(), downloadBugreport: vi.fn(),
}))
const runGuidance = vi.hoisted(() => vi.fn())
vi.mock('@/api/diagnostics', () => api)
vi.mock('@/composables/useGuidanceActions', () => ({ useGuidanceActions: () => ({ run: runGuidance }) }))

async function open(extraProps: Record<string, unknown> = {}) {
  setActivePinia(createPinia())
  const w = mount(BugReportDialog, {
    props: { modelValue: false, ...extraProps },
    global: { plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })], stubs: { Teleport: true } },
  })
  await w.setProps({ modelValue: true })
  await flushPromises()
  return w
}

describe('BugReportDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getBugreport.mockResolvedValue({ markdown_short: 'm', text_full: 't', suggested_description: '' })
    api.checkProxyAvailable.mockResolvedValue({ available: true })
  })

  it('shows the minimum lengths as hints before anything is typed', async () => {
    const w = await open()
    expect(w.text()).toContain('At least 5 characters')
    expect(w.text()).toContain('At least 10 characters')
  })

  it('shows the load error inside the dialog with Retry that reloads', async () => {
    api.getBugreport.mockRejectedValueOnce(new Error('500'))
    const w = await open()
    const alert = w.get('[data-load-error]')
    expect(alert.text()).toContain(en.bugreport.loadFailed)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(api.getBugreport).toHaveBeenCalledTimes(2)
    expect(w.find('[data-load-error]').exists()).toBe(false)
  })

  it('labels the submit button by the chosen method', async () => {
    const w = await open()
    const submit = () => w.findAll('button').filter((b) => b.text().includes(en.bugreport.submitBy.github) || b.text().includes(en.bugreport.submitBy.proxy) || b.text().includes(en.bugreport.submitBy.copy))
    expect(submit()[0]!.text()).toContain(en.bugreport.submitBy.github)
    await w.findAll('button').find((b) => b.text() === en.bugreport.method.copy)!.trigger('click')
    expect(submit()[0]!.text()).toContain(en.bugreport.submitBy.copy)
  })

  it('renders likely causes from pre-submit classifier and runs guidance action', async () => {
    api.getBugreport.mockResolvedValue({
      markdown_short: 'm',
      text_full: 't',
      suggested_description: '',
      likely_causes: [
        {
          code: 'ma_not_connected',
          title: 'Music Assistant is not connected',
          hint: 'Reconnect MA in settings.',
          action_key: 'open_ma_settings',
          confidence: 'high',
        },
      ],
    })
    const w = await open()
    const box = w.get('[data-likely-causes]')
    expect(box.text()).toContain('Music Assistant is not connected')
    await box.get('button').trigger('click')
    await flushPromises()
    expect(runGuidance).toHaveBeenCalledWith({
      key: 'open_ma_settings',
      label: 'Music Assistant is not connected',
    })
  })

  it('caps overly long GitHub issue URLs while keeping user description intact', async () => {
    const hugeDiag = 'x'.repeat(12000)
    api.getBugreport.mockResolvedValue({
      markdown_short: hugeDiag,
      text_full: 't',
      suggested_description: '',
    })
    const winOpen = vi.spyOn(window, 'open').mockImplementation(() => null)
    try {
      const w = await open({
        initialDescription: 'My speaker stutters after resume.',
        aiAnalysis: 'RF interference on 2.4GHz.',
      })
      await w.find('input[type="text"]').setValue('Speaker stutters frequently')
      await flushPromises()
      const submitBtn = w.findAll('button').find((b) => b.text().includes(en.bugreport.submitBy.github))!
      await submitBtn.trigger('click')
      await flushPromises()
      expect(winOpen).toHaveBeenCalledTimes(1)
      const url = String(winOpen.mock.calls[0]![0])
      expect(url.length).toBeLessThanOrEqual(7600)
      expect(decodeURIComponent(url)).toContain('My+speaker+stutters')
    } finally {
      winOpen.mockRestore()
    }
  })
})
