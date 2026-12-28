import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import HistoryView from '../src/components/HistoryView.vue'
import { week } from '../src/history'
import { arrive, count, moves } from '../src/motion/motion'
import OrbView from '../src/motion/OrbView.vue'
import { setLang } from '../src/i18n'
import type { HistoryEntry } from '../src/types'
import { mockApi } from './fixtures'

const at = (y: number, m: number, d: number, h = 0) => new Date(y, m - 1, d, h).getTime()
const entry = (over: Partial<HistoryEntry>): HistoryEntry => ({ uid: 'a', text: 'open mail', mode: 'dry-run', app: null, state: 'done', started_ms: Date.now(), lines: [], error: null, ...over })
afterEach(() => vi.unstubAllGlobals())

describe('week', () => {
  it('counts each task on its own day and leaves out what is older or later', () => {
    const now = new Date(2026, 11, 28, 9)
    const days = week([
      entry({ started_ms: at(2026, 12, 28) }), entry({ started_ms: at(2026, 12, 28, 23), state: 'failed' }), entry({ started_ms: at(2026, 12, 28, 8), state: 'stopped' }),
      entry({ started_ms: at(2026, 12, 22) }), entry({ started_ms: at(2026, 12, 21, 23) }), entry({ started_ms: at(2026, 12, 29) }),
    ], now)
    expect(days.map((d) => d.total)).toEqual([1, 0, 0, 0, 0, 0, 3])
    expect(days[6]).toMatchObject({ done: 1, failed: 1, other: 1 })
  })
  it('keeps seven whole days when the clock changes', () => {
    const days = week([entry({ started_ms: at(2026, 3, 29, 12) })], new Date(2026, 3 - 1, 31, 12))
    expect(days.map((d) => new Date(d.start).getHours())).toEqual(Array(7).fill(0))
    expect(days.map((d) => d.total)).toEqual([0, 0, 0, 0, 1, 0, 0])
  })
  it('shows only the day that was pressed, and all of them on a second press', async () => {
    setLang('en')
    const today = entry({ uid: 'now' })
    const before = entry({ uid: 'then', state: 'failed', started_ms: Date.now() - 2 * 86_400_000 })
    const w = mount(HistoryView, { props: { api: mockApi({ historyList: vi.fn(async () => [today, before]) }).api } })
    await flushPromises()
    const day = w.findAll('.week-day')[4]!
    expect(day.attributes('aria-label')).toContain('1 tasks, 0 done, 1 failed')
    await day.trigger('click')
    expect(w.findAll('.group .row').map((r) => r.attributes('data-uid'))).toEqual(['then'])
    expect(day.attributes('aria-pressed')).toBe('true')
    await day.trigger('click')
    expect(w.findAll('.group .row')).toHaveLength(2)
    await vi.waitFor(() => expect(w.get('[data-testid="week-total"]').text()).toBe('2'), 3000)
  })
})

describe('movement', () => {
  const reduce = (on: boolean) => vi.stubGlobal('matchMedia', () => ({ matches: on }))
  it('stays still with "reduce motion" on: numbers are right at once, nothing is hidden', () => {
    reduce(true)
    expect(moves()).toBe(false)
    const seen: number[] = []
    count(40, (n) => seen.push(n))
    expect(seen).toEqual([40])
    const el = document.createElement('p')
    arrive([el])
    expect(el.getAttribute('style')).toBeNull()
  })
  it('always ends on the number itself', async () => {
    reduce(false)
    const seen: number[] = []
    count(40, (n) => seen.push(n))
    await vi.waitFor(() => expect(seen.at(-1)).toBe(40), 3000)
    expect(Math.max(...seen)).toBe(40)
  })
  it('keeps the picture where there is no 3D', async () => {
    const w = mount(OrbView, { props: { mood: 'idle' } })
    await flushPromises()
    expect(w.find('img.logo').exists()).toBe(true)
    await w.setProps({ mood: 'listening', level: 0.5 })
    expect(w.attributes('data-mood')).toBe('listening')
    w.unmount()
  })
})
