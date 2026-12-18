import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import en from '@/i18n/locales/en.json'
import DelayLiveTuner from '@/components/devices/DelayLiveTuner.vue'
import { setLatency } from '@/api/devices'

vi.mock('@/api/devices', () => ({
  setLatency: vi.fn().mockResolvedValue({ field: 'static_delay_ms', value: 0 }),
}))

function mountTuner(props: { delayMs?: number; disabled?: boolean; playing?: boolean; compact?: boolean } = {}) {
  return mount(DelayLiveTuner, {
    props: {
      deviceId: 'dev-1',
      delayMs: props.delayMs ?? 300,
      disabled: props.disabled ?? false,
      playing: props.playing ?? true,
      compact: props.compact ?? false,
    },
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })],
    },
  })
}

describe('DelayLiveTuner', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('sends throttled preview:true on slider drag and persists preview:false on change', async () => {
    const w = mountTuner({ delayMs: 300 })
    const slider = w.get('[data-testid="delay-zoom-slider"]')
    expect(slider.attributes('min')).toBe('50')
    expect(slider.attributes('max')).toBe('550')

    await slider.setValue('312')
    await slider.trigger('input')
    vi.advanceTimersByTime(160)
    await flushPromises()
    expect(setLatency).toHaveBeenCalledWith('dev-1', 312, { field: 'static_delay_ms', source: 'manual', preview: true })

    await slider.setValue('318')
    await slider.trigger('change')
    await flushPromises()
    expect(setLatency).toHaveBeenLastCalledWith('dev-1', 318, { field: 'static_delay_ms', source: 'manual' })
    expect(w.get('[data-testid="delay-revert-btn"]').exists()).toBe(true)
  })

  it('nudges delay in fine steps, re-centers zoom near window edges, and reverts to baseline', async () => {
    const w = mountTuner({ delayMs: 300 })
    const plus50 = w.findAll('[data-testid="delay-nudge-btn"]').find((b) => b.attributes('data-step') === '50')!
    await plus50.trigger('click')
    await flushPromises()
    expect(setLatency).toHaveBeenCalledWith('dev-1', 350, { field: 'static_delay_ms', source: 'manual' })
    expect(w.get('[data-testid="delay-live-value"]').text()).toBe('350 ms')

    // Nudge to slider edge (550 ms) triggers zoom window re-centering around 550 ms
    for (let i = 0; i < 4; i++) {
      await plus50.trigger('click')
    }
    await flushPromises()
    expect(w.get('[data-testid="delay-zoom-slider"]').attributes('min')).toBe('300')
    expect(w.get('[data-testid="delay-zoom-slider"]').attributes('max')).toBe('800')

    await w.get('[data-testid="delay-revert-btn"]').trigger('click')
    await flushPromises()
    expect(setLatency).toHaveBeenLastCalledWith('dev-1', 300, { field: 'static_delay_ms', source: 'manual' })
    expect(w.find('[data-testid="delay-revert-btn"]').exists()).toBe(false)
  })

  it('disables slider and buttons when measurement mode locks timing', () => {
    const w = mountTuner({ disabled: true })
    expect(w.get('[data-testid="delay-zoom-slider"]').attributes('disabled')).toBeDefined()
    for (const btn of w.findAll('[data-testid="delay-nudge-btn"]')) {
      expect(btn.attributes('disabled')).toBeDefined()
    }
  })
})
