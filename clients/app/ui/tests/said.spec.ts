import { afterEach, expect, it } from 'vitest'
import { said, saidAll, setLang, tables } from '../src/i18n'
import type { Lang, SaidPart } from '../src/types'
import { kept } from '../src/undo/words'

// What the brain says, in the picked language (OPA-oth-19).
afterEach(() => setLang('en'))

const typed = { key: 'step.type.many.in', with: { n: '6', where: '{app}', app: 'Notes' } }

it('is the English text in English, and for anything it does not know', () => {
  expect(said('Typed', typed)).toBe('Typed')
  setLang('hi')
  expect(said('Typed', null)).toBe('Typed')
  expect(said('Typed', { key: 'step.newer', with: {} })).toBe('Typed')
  expect(said('Typed', { key: typed.key, with: { n: '6' } })).toBe('Typed')
})

it('fills the names in once, as they are', () => {
  for (const l of ['nl', 'hi', 'ta'] as Lang[]) {
    setLang(l)
    const s = said('Typed', typed)
    expect(s).toContain('{app}')
    expect(s).toContain('Notes')
    expect(s).toContain('6')
  }
})

it('keeps the exact command of a question and translates its reasons', () => {
  const command = 'press #12 (button "Send")'
  const parts = [{ text: command }, { text: "this can't be undone", say: { key: 'ask.cant', with: {} } }]
  expect(saidAll('x', parts)).toBe('x')
  for (const l of ['nl', 'hi', 'ta'] as Lang[]) {
    setLang(l)
    expect(saidAll('x', parts)).toBe(`${command}. ${tables[l]['ask.cant']}`)
    expect(saidAll('x', [])).toBe('x')
  }
})

it('says why something was kept', () => {
  setLang('ta')
  const row = { action: 'a', kind: 'ui.type', outcome: 'conflict' as const, reason: 'Title changed since.', say: { key: 'why.changed', with: { name: 'Title' } } }
  expect(kept({ task: 't', undone: 0, stopped: true, rows: [row] })[0]!.why).toBe(tables.ta['why.changed']!.replace('{name}', 'Title'))
})

it('asks about an undo and tells the demo in the picked language', () => {
  const ask: SaidPart[] = [{ text: 'Undo this', say: { key: 'ask.undo.one', with: {} } }, { text: 'Created the folder Music', say: { key: 'step.mkdir', with: { name: 'Music' } } }]
  expect(saidAll('Undo this? Created the folder Music', ask)).toBe('Undo this? Created the folder Music')
  setLang('nl')
  expect(saidAll('Undo this? Created the folder Music', ask)).toBe('Dit ongedaan maken. Map Music gemaakt')
  expect(said('Undid 19 changes.', { key: 'demo.undone', with: { n: '19' } })).toMatch(/^19 wijzigingen/)
})
