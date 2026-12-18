import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import en from '@/i18n/locales/en.json'
import GroupSyncTuneDrawer from '@/components/ma/GroupSyncTuneDrawer.vue'
import { setLatency } from '@/api/devices'
import { setMute } from '@/api/playback'
import { makeDevice } from '../../fixtures/device'

vi.mock('@/api/devices', () => ({
  setLatency: vi.fn().mockResolvedValue({ field: 'static_delay_ms', value: 0 }),
}))
vi.mock('@/api/playback', () => ({
  setMute: vi.fn().mockResolvedValue({ muted: true }),
}))

describe('GroupSyncTuneDrawer', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('lists group speakers, toggles mute, adjusts delay live, and reverts all changes', async () => {
    const devA = makeDevice({ id: 'spk-a', name: 'Kitchen @ bridge', audio: { static_delay_ms: 120, muted: false } })
    const devB = makeDevice({ id: 'spk-b', name: 'Patio @ bridge', audio: { static_delay_ms: 210, muted: false } })

    const w = mount(GroupSyncTuneDrawer, {
      props: {
        modelValue: true,
        groupName: 'Living Room Group',
        devices: [devA, devB],
      },
      global: {
        plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })],
        stubs: { Teleport: true },
      },
    })

    expect(w.findAll('[data-testid="group-tune-device"]')).toHaveLength(2)
    expect(w.text()).toContain('Kitchen')
    expect(w.text()).toContain('Patio')

    await w.findAll('[data-testid="group-tune-mute"]')[0]!.trigger('click')
    await flushPromises()
    expect(setMute).toHaveBeenCalledWith('spk-a', true)

    const firstNudgePlus10 = w
      .findAll('[data-testid="group-tune-device"]')[0]!
      .findAll('[data-testid="delay-nudge-btn"]')
      .find((b) => b.attributes('data-step') === '10')!
    await firstNudgePlus10.trigger('click')
    await flushPromises()
    expect(setLatency).toHaveBeenCalledWith('spk-a', 130, { field: 'static_delay_ms', source: 'manual' })

    // Simulate updated snapshot from bridge SSE so drawer detects dirty device
    await w.setProps({
      devices: [
        makeDevice({ id: 'spk-a', name: 'Kitchen @ bridge', audio: { static_delay_ms: 130, muted: false } }),
        devB,
      ],
    })
    await w.get('[data-testid="group-tune-revert-all"]').trigger('click')
    await flushPromises()
    expect(setLatency).toHaveBeenLastCalledWith('spk-a', 120, { field: 'static_delay_ms', source: 'manual' })
  })
})
