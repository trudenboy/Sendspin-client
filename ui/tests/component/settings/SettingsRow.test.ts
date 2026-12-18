import { describe, it, expect, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { setActivePinia, createPinia } from 'pinia'
import SettingsRow from '@/components/settings/SettingsRow.vue'
import SettingField from '@/components/settings/SettingField.vue'
import { useConfigStore } from '@/stores/config'
import en from '@/i18n/locales/en.json'

function createTestI18n() {
  return createI18n({ legacy: false, locale: 'en', messages: { en } })
}

describe('SettingsRow', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('stacks label and full-width control vertically when wide is true without sm:flex-row override', () => {
    const w = mount(SettingsRow, {
      props: {
        label: 'Trusted proxies',
        help: 'One IP or CIDR per line',
        wide: true,
      },
      slots: {
        default: '<textarea data-testid="control" />',
      },
      global: { plugins: [createTestI18n()] },
    })

    const rootClasses = w.classes()
    expect(rootClasses).toContain('flex-col')
    expect(rootClasses).toContain('items-stretch')
    expect(rootClasses).not.toContain('sm:flex-row')
    expect(rootClasses).not.toContain('sm:justify-between')

    const labelColumn = w.findAll(':scope > div')[0]
    expect(labelColumn.classes()).not.toContain('sm:flex-1')

    const controlWrapper = w.findAll(':scope > div')[1]
    expect(controlWrapper.classes()).toContain('w-full')
    expect(controlWrapper.classes()).not.toContain('sm:max-w-[55%]')
  })

  it('uses horizontal sm:flex-row layout when wide is false', () => {
    const w = mount(SettingsRow, {
      props: {
        label: 'Web port',
        help: 'HTTP listening port',
        wide: false,
      },
      slots: {
        default: '<input data-testid="control" />',
      },
      global: { plugins: [createTestI18n()] },
    })

    const rootClasses = w.classes()
    expect(rootClasses).toContain('sm:flex-row')
    expect(rootClasses).toContain('sm:justify-between')
    expect(rootClasses).not.toContain('items-stretch')

    const labelColumn = w.findAll(':scope > div')[0]
    expect(labelColumn.classes()).toContain('sm:flex-1')

    const controlWrapper = w.findAll(':scope > div')[1]
    expect(controlWrapper.classes()).toContain('sm:max-w-[55%]')
    expect(controlWrapper.classes()).not.toContain('w-full')
  })

  it('renders TRUSTED_PROXIES (kind: list) with wide stacked layout above the textarea', () => {
    useConfigStore().config = { TRUSTED_PROXIES: ['127.0.0.1'] } as never
    const w = mount(SettingField, {
      props: {
        field: { key: 'TRUSTED_PROXIES', kind: 'list', advanced: true },
      },
      global: { plugins: [createTestI18n()] },
    })

    const row = w.findComponent(SettingsRow)
    expect(row.props('wide')).toBe(true)
    expect(row.classes()).toContain('flex-col')
    expect(row.classes()).toContain('items-stretch')
    expect(row.classes()).not.toContain('sm:flex-row')
  })
})
