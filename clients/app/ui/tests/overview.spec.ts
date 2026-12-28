import { flushPromises, mount } from '@vue/test-utils'
// @ts-expect-error no Node types here
import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setLang } from '../src/i18n'
import OverviewApp from '../src/overview/OverviewApp.vue'
import OverviewWindow from '../src/overview/OverviewWindow.vue'
import type { Overview } from '../src/overview/types'
// @ts-expect-error a plain script
import { OUT, sources } from '../scripts/overview.mjs'

const zero: Overview = {
  now: 1_800_000_000, keep_days: 30, days: Array.from({ length: 30 }, (_, i) => ({ start: 1_800_000_000 - (29 - i) * 86400, made: 0, undone: 0 })),
  hours: Array(24).fill(0), made: 0, undone: 0, can_undo: 0, approved: 0, tasks: 0, local_tasks: 0, sent: {}, uncounted: 0, cost: { usd: 0, reported: 0, plan: 0, unknown: 0 }, apps: [], tape: [],
}
const some: Overview = {
  ...zero, made: 3, undone: 1, can_undo: 2, tasks: 2, local_tasks: 1, sent: { requests: 4, screenshots: 2 }, apps: [{ name: 'Notes', made: 3 }],
  tape: [{ at: 1_800_000_000, text: 'Typed <b>4</b> characters', state: 'undone', can_undo: false }],
}
afterEach(() => vi.useRealTimers())

describe('the overview', () => {
  setLang('en')
  it('says the same in words as it draws, and shows text as text', async () => {
    const w = mount(OverviewApp, { props: { data: some } })
    await flushPromises()
    expect(w.text()).toContain('changes made for you')
    expect(w.text()).toContain('Typed <b>4</b> characters, undone')
    expect(w.find('ol b').exists()).toBe(false)
    expect(w.text()).toContain('of 2 tasks')
    await w.setProps({ data: zero })
    expect(w.text()).toContain('No app yet.')
    w.unmount()
  })

  it('counts again when a receipt changes, once for a burst, and offers a retry', async () => {
    vi.useFakeTimers()
    let hear = () => {}
    const overview = vi.fn().mockRejectedValueOnce('no').mockResolvedValue(some)
    const api = { boot: async () => ({ lang: 'en' as const }), onLanguage: async () => () => {}, overview, onReceipts: async (f: () => void) => ((hear = f), () => {}) }
    const w = mount(OverviewWindow, { props: { api: api as never } })
    await flushPromises()
    expect(w.get('[role=alert]').text()).toContain('could not be read')
    await w.get('button').trigger('click')
    await flushPromises()
    expect(w.find('[role=alert]').exists()).toBe(false)
    hear(), hear(), hear()
    await vi.advanceTimersByTimeAsync(500)
    expect(overview).toHaveBeenCalledTimes(3)
    w.unmount()
  })

  it('the page inside the Mac app was made from these sources and can load nothing', () => {
    const page = readFileSync(OUT, 'utf8')
    expect(page.slice(0, 300), 'run: npm run overview').toContain(`Sources: ${sources()}`)
    expect(page).toContain("default-src 'none'")
    expect(page.match(/<script/g)).toHaveLength(1)
  })
})
