import { describe, expect, it, vi } from 'vitest'
import { i18n, loadLocale, setLocale, availableLocales, matchLocale, isRtlLocale } from '@/i18n'

describe('lazy locales', () => {
  it('bundles only English up front', async () => {
    vi.resetModules()
    const fresh = await import('@/i18n')
    expect(Object.keys(fresh.i18n.global.messages.value)).toEqual(['en'])
  })

  it('lists the locale files it can load, English first', () => {
    expect(availableLocales()[0]).toBe('en')
    expect(availableLocales()).toContain('ru')
  })

  it('lists every shipped language and sorts by its own name', () => {
    const locales = availableLocales()
    expect(locales).toEqual(
      expect.arrayContaining(['ar', 'de', 'es', 'fr', 'he', 'hi', 'it', 'ja', 'ko', 'pt', 'si', 'ta', 'tr', 'zh-Hans']),
    )
    expect(locales.indexOf('de')).toBeLessThan(locales.indexOf('ja'))
  })

  it('loads Russian on demand and switches to it', async () => {
    await setLocale('ru')
    expect(i18n.global.locale.value).toBe('ru')
    expect(Object.keys(i18n.global.messages.value)).toContain('ru')
    expect(i18n.global.t('header.language')).not.toBe('Language')
    await setLocale('en')
    expect(i18n.global.t('header.language')).toBe('Language')
  })

  it('ignores a locale it has no file for', async () => {
    await setLocale('xx')
    expect(i18n.global.locale.value).toBe('en')
    expect(await loadLocale('xx')).toBe(false)
  })

  it('maps browser tags to a supported locale', () => {
    expect(matchLocale('ar')).toBe('ar')
    expect(matchLocale('ar-SA')).toBe('ar')
    expect(matchLocale('ar-EG')).toBe('ar')
    expect(matchLocale('pt-BR')).toBe('pt')
    expect(matchLocale('pt-PT')).toBe('pt')
    expect(matchLocale('he-IL')).toBe('he')
    expect(matchLocale('iw')).toBe('he')
    expect(matchLocale('hi-IN')).toBe('hi')
    expect(matchLocale('si-LK')).toBe('si')
    expect(matchLocale('ta-IN')).toBe('ta')
    expect(matchLocale('ru-RU')).toBe('ru')
    expect(matchLocale('RU')).toBe('ru')
    expect(matchLocale('en-GB')).toBe('en')
    expect(matchLocale('de-DE')).toBe('de')
    expect(matchLocale('es-419')).toBe('es')
    expect(matchLocale('fr-CA')).toBe('fr')
    expect(matchLocale('it-IT')).toBe('it')
    expect(matchLocale('ja-JP')).toBe('ja')
    expect(matchLocale('ko-KR')).toBe('ko')
    expect(matchLocale('tr-TR')).toBe('tr')
    expect(matchLocale('zh-CN')).toBe('zh-Hans')
    expect(matchLocale('zh-Hans')).toBe('zh-Hans')
    expect(matchLocale('zh')).toBe('zh-Hans')
    expect(matchLocale('zh-TW')).toBeNull()
    expect(matchLocale('zh-Hant')).toBeNull()
    expect(matchLocale('xx')).toBeNull()
    expect(matchLocale(null)).toBeNull()
  })

  it('tracks RTL direction for Arabic/Hebrew and resets to LTR for English', async () => {
    expect(isRtlLocale('ar')).toBe(true)
    expect(isRtlLocale('ar-SA')).toBe(true)
    expect(isRtlLocale('he')).toBe(true)
    expect(isRtlLocale('he-IL')).toBe(true)
    expect(isRtlLocale('en')).toBe(false)
    await setLocale('ar')
    expect(document.documentElement.lang).toBe('ar')
    expect(document.documentElement.dir).toBe('rtl')
    await setLocale('he')
    expect(document.documentElement.lang).toBe('he')
    expect(document.documentElement.dir).toBe('rtl')
    await setLocale('en')
    expect(document.documentElement.lang).toBe('en')
    expect(document.documentElement.dir).toBe('ltr')
  })
})
