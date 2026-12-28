import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/App.vue'
import AiModels from '../src/components/AiModels.vue'
import HistoryView from '../src/components/HistoryView.vue'
import OnboardingView from '../src/components/OnboardingView.vue'
import SettingsView from '../src/components/SettingsView.vue'
import ShareView from '../src/components/ShareView.vue'
import type { Overview } from '../src/overview/types'
import { setLang } from '../src/i18n'
import OverviewApp from '../src/overview/OverviewApp.vue'
import PillApp from '../src/overlay/PillApp.vue'
import { emptyOverlay, emptyReceipts } from '../src/types'
import ReceiptApp from '../src/undo/ReceiptApp.vue'
import { aiView, mockApi, view } from './fixtures'

const CONTROLS = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [tabindex="0"], [role=button], [role=switch], [role=radio], [role=tab], [role=slider], canvas, img, svg'

const words = (e: Element | null) => {
  if (!e) return ''
  const c = e.cloneNode(true) as Element
  c.querySelectorAll('[aria-hidden=true], select, input, textarea').forEach((x) => x.remove())
  return (c.textContent ?? '').replace(/\s+/g, ' ').trim()
}

/** What Narrator would call this control; "" is a control without a name. A
 *  placeholder is no name: it goes away once something is typed. */
export function spokenName(e: Element, root: Element): string {
  const by = (e.getAttribute('aria-labelledby') ?? '').split(/\s+/).filter(Boolean).map((id) => words(root.querySelector(`[id="${id}"]`))).join(' ').trim()
  if (by) return by
  const own = e.getAttribute('aria-label')?.trim() || (e.tagName === 'IMG' ? e.getAttribute('alt')?.trim() : '')
  if (own) return own
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName)) {
    if (/^(submit|button)$/.test(e.getAttribute('type') ?? '')) return e.getAttribute('value') ?? ''
    return words(e.id ? root.querySelector(`label[for="${e.id}"]`) : null) || words(e.closest('label'))
  }
  return words(e) || e.getAttribute('title')?.trim() || ''
}

const nameless = (w: VueWrapper) => [...w.element.parentElement!.querySelectorAll(CONTROLS)]
  .filter((e) => !e.closest('[aria-hidden=true]') && !(e.tagName === 'IMG' && e.getAttribute('alt') === ''))
  .filter((e) => !spokenName(e, w.element.parentElement!)).map((e) => e.outerHTML.slice(0, 160))

const zero: Overview = {
  now: 1_800_000_000, keep_days: 30, days: Array.from({ length: 30 }, (_, i) => ({ start: 1_800_000_000 - (29 - i) * 86400, made: 0, undone: 0 })),
  hours: Array(24).fill(0), made: 0, undone: 0, can_undo: 0, approved: 0, tasks: 0, local_tasks: 0, sent: {}, uncounted: 0, cost: { usd: 0, reported: 0, plan: 0, unknown: 0 }, apps: [], tape: [],
}
const brain = { state: 'connected' } as never
const full = () => view({ drive_available: true }, { voice_on: true, never_touch: ['Bank'], private_app: 'firefox' })

describe('every control has a name for Narrator', () => {
  beforeEach(() => setLang('en'))

  it.each(['en', 'nl', 'hi', 'ta'] as const)('on every screen, in %s', async (l) => {
    setLang(l)
    const api = mockApi({ boot: vi.fn(async () => ({ lang: l, fake: true, backend: 'fake', modes: ['dry-run', 'background', 'guide', 'drive'], gated: [], brain: { state: 'connected' } })) }).api
    const screens: Record<string, VueWrapper> = {
      main: mount(App, { props: { api }, attachTo: document.body }),
      settings: mount(SettingsView, { props: { api, view: full(), ai: aiView(), brain } }),
      ai: mount(AiModels, { props: { api, ai: aiView(), brain } }),
      history: mount(HistoryView, { props: { api } }),
      share: mount(ShareView, { props: { api, view: full(), ai: aiView() } }),
    }
    await flushPromises()
    for (const [name, w] of Object.entries(screens)) {
      // Open what can be opened, so the parts inside are checked too.
      for (const b of w.findAll('[aria-expanded=false]')) { await b.trigger('click'); await flushPromises() }
      expect(nameless(w), name).toEqual([])
      w.unmount()
    }
  })

  it('on every step of the welcome', async () => {
    for (const step of ['demo', 'agent', 'share', 'permissions', 'voice', 'practice']) {
      const flow = { flow: { step, seen: ['demo', step], finished: false }, can_continue: true, can_back: true, can_skip: true, skip_target: 'share', may_send: false, can_finish: true, consent_covered: true, permissions_ok: true }
      const api = mockApi({ onboarding: vi.fn(async () => flow) }).api
      const w = mount(OnboardingView, { props: { api, view: view(), ai: aiView(), brain } })
      await flushPromises()
      if (step !== 'share') expect(w.find(`[data-testid="page-${step}"]`).exists(), step).toBe(true)
      expect(nameless(w), step).toEqual([])
      w.unmount()
    }
  })

  it('on the receipt, the question and the overview', async () => {
    const line = { text: 'Typed 4 characters', state: 'done', can_undo: true, approved: false }
    const receipt = { task: 't', request: 'fill in', outcome: 'finished', provider: 'Ollama', local: true, sent: { requests: 1, screenshots: 0 }, started: 1798354209, can_undo: 1, lines: [line] }
    const r = mount(ReceiptApp, { props: { api: mockApi({ receiptsModel: vi.fn(async () => ({ ...emptyReceipts, available: true, rev: 1, receipt })) }).api } })
    const p = mount(PillApp, { props: { api: mockApi({ overlayModel: vi.fn(async () => ({ ...emptyOverlay, rev: 1, confirm: { confirm_id: 'k', summary: 'press return (send)', countdown_s: 3 } })) }).api } })
    const o = mount(OverviewApp, { props: { data: { ...zero, made: 3, undone: 1, can_undo: 2, tasks: 2, apps: [{ name: 'Notes', made: 3 }] } } })
    await flushPromises()
    for (const [name, w] of Object.entries({ r, p, o })) {
      expect(w.text().length, name).toBeGreaterThan(5)
      expect(nameless(w), name).toEqual([])
      w.unmount()
    }
  })
})

it('a control without a name is found', () => {
  const w = mount({ template: '<div><button><svg /></button><input placeholder="Key"><label>Name <input></label><button aria-label="Close"><i /></button></div>' })
  expect(nameless(w).length).toBe(3) // the icon button, its picture and the input with only a placeholder
})
