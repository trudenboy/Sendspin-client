import { describe, it, expect } from 'vitest'
import en from '@/i18n/locales/en.json'
import ru from '@/i18n/locales/ru.json'
import { ALL_FIELDS, SECTIONS } from '@/settings/layout'
import { BRIDGE_FIELD_META } from '@/settings/schemaMeta'

const get = (m: unknown, path: string) => path.split('.').reduce<any>((o, k) => o?.[k], m)

describe('bridge sync & EXPERIMENTAL_AIR_SENSOR settings', () => {
  it('places bridge-level sync settings in the experimental bridgeSync section, off by default', () => {
    const bridgeSync = SECTIONS.find((s) => s.id === 'bridgeSync')!
    const audio = SECTIONS.find((s) => s.id === 'audio')!
    expect(bridgeSync.experimental).toBe(true)
    expect(bridgeSync.fields.map((f) => f.key)).toEqual([
      'PLAYOUT_SYNC',
      'EXPERIMENTAL_AIR_SENSOR',
      'PLAYOUT_DIAG',
      'SENDSPIN_PLAYOUT_DEBUG',
      'SENDSPIN_AIR_DEBUG',
      'PLAYOUT_RATE',
    ])
    for (const f of bridgeSync.fields.slice(0, 3)) expect(f.advanced).not.toBe(true)
    for (const f of bridgeSync.fields.slice(3)) expect(f.advanced).toBe(true)
    expect(BRIDGE_FIELD_META.PLAYOUT_SYNC.default).toBe('off')
    expect(BRIDGE_FIELD_META.EXPERIMENTAL_AIR_SENSOR.default).toBe(false)
    expect(BRIDGE_FIELD_META.PLAYOUT_DIAG.default).toBe(false)

    const compensate = ALL_FIELDS.find((x) => x.key === 'COMPENSATE_OUTPUT_LATENCY')!
    expect(compensate.advanced).toBe(true)
    expect(audio.fields).toContain(compensate)
    expect(BRIDGE_FIELD_META.COMPENSATE_OUTPUT_LATENCY.default).toBe(true)

    const mcp = SECTIONS.find((s) => s.id === 'mcp')!
    expect(mcp.experimental).toBe(true)
    expect(BRIDGE_FIELD_META.AI_ENABLED.default).toBe(false)
    expect(BRIDGE_FIELD_META.MCP_ENABLED.default).toBe(false)
  })

  it.each([['en', en], ['ru', ru]])('has label and help in %s mentioning the requirements', (_l, m) => {
    expect(get(m, 'settings.fields.EXPERIMENTAL_AIR_SENSOR.label')).toBeTruthy()
    const help = get(m, 'settings.fields.EXPERIMENTAL_AIR_SENSOR.help') as string
    expect(help).toMatch(/CAP_NET_RAW/)
    expect(help).toMatch(/SBC/)
  })
})
