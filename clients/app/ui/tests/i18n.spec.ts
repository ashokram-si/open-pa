import { describe, expect, it } from 'vitest'
import { langFromLocale, tables, translate } from '../src/i18n'

const all = ['en', 'nl', 'hi', 'ta'] as const

describe('i18n', () => {
  it('has the same keys and the same blanks in every language, none empty', () => {
    const blanks = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort()
    for (const l of all) {
      expect(Object.keys(tables[l]).sort()).toEqual(Object.keys(tables.en).sort())
      for (const [k, v] of Object.entries(tables[l])) {
        expect(v.trim(), `${l}:${k}`).not.toBe('')
        expect(blanks(v), `${l}:${k}`).toEqual(blanks(tables.en[k]!))
      }
    }
  })
  it('keeps what must be said as the brain hears it', () => {
    for (const l of ['hi', 'ta'] as const)
      for (const k of ['undo.phrase', 'say.1', 'say.2', 'say.3', 'say.4', 'say.5', 'say.6']) expect(tables[l][k], `${l}:${k}`).toBe(tables.en[k])
  })
  it('never says that something can be undone where English says it cannot', () => {
    for (const l of all) {
      expect(tables[l]['approve.final']).not.toBe(tables[l]['approve.ok'])
      expect(tables[l]['receipt.mark.fixed']).not.toBe(tables[l]['receipt.mark.undone'])
      expect(tables[l]['undo.ask.title']).not.toBe(tables[l]['undo.ask.final'])
      expect(tables[l]['approve.do']).not.toBe(tables[l]['pill.cancel'])
    }
  })
  it('uses Hindi and Tamil only when picked', () => {
    expect([langFromLocale('hi-IN'), langFromLocale('ta-IN')]).toEqual(['en', 'en'])
  })
  it('follows the OS language: Dutch for nl, English otherwise', () => {
    expect(langFromLocale('nl-NL')).toBe('nl')
    expect(langFromLocale('nl_BE.UTF-8')).toBe('nl')
    expect(langFromLocale('en-US')).toBe('en')
    expect(langFromLocale('de-DE')).toBe('en')
    expect(langFromLocale('')).toBe('en')
    expect(langFromLocale(undefined)).toBe('en')
  })
  it('falls back to English, then to the key', () => {
    expect(translate('nl', 'tasks.stop')).toBe('Stop')
    expect(translate('nl', 'tray.quit')).toBe('Open PA afsluiten')
    expect(translate('nl', 'no.such')).toBe('no.such')
  })
  it('has no em dashes', () => {
    for (const l of all)
      for (const v of Object.values(tables[l])) expect(v).not.toContain('—')
  })
})
