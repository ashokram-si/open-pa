import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Api } from '../src/api'
import { setLang, tables } from '../src/i18n'
import OverlayApp from '../src/overlay/OverlayApp.vue'
import PillApp from '../src/overlay/PillApp.vue'
import { emptyOverlay, type OverlayModel, type Lang } from '../src/types'

function fakeApi(initial: Partial<OverlayModel> = {}, lang: Lang = 'en') {
  let push: (m: OverlayModel) => void = () => {}
  let speak: (l: Lang) => void = () => {}
  const api = {
    boot: vi.fn(async () => ({ lang })),
    onLanguage: vi.fn(async (f: (l: Lang) => void) => ((speak = f), () => {})),
    overlayModel: vi.fn(async () => ({ ...emptyOverlay, ...initial })),
    onOverlay: vi.fn(async (f: (m: OverlayModel) => void) => {
      push = f
      return () => {}
    }),
    confirmAnswer: vi.fn(async () => {}),
    fitCard: vi.fn(async () => {}),
  } as unknown as Api
  return { api, speak: (l: Lang) => speak(l), push: (m: Partial<OverlayModel>) => push({ ...emptyOverlay, ...m }) }
}

beforeEach(() => setLang('en'))

describe('OverlayApp', () => {
  it('shows nothing of the companion while idle, and never takes input', async () => {
    const { api } = fakeApi()
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    expect(w.find('[data-testid="companion"]').exists()).toBe(false)
    expect(w.find('button').exists()).toBe(false)
    expect(w.find('input').exists()).toBe(false)
  })

  it.each([
    [[0.2, 0.3], '20%', 'translate(0px)'],
    [[0.9, 0.95], '90%', 'translate(calc(-100% - 36px), calc(-100% - 36px))'],
  ] as const)('asks beside the pointer at %s, with no button and no companion', async (at, left, transform) => {
    const { api } = fakeApi({ question: { text: 'undo that', keys: 'ctrl+alt+shift+Backspace', at: [...at] } })
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    const q = w.get('[data-testid="question"]')
    expect(q.text()).toBe('Undo that? ctrl+alt+shift+Backspace shows it')
    expect((q.element as HTMLElement).style.left).toBe(left)
    expect((q.element as HTMLElement).style.transform).toBe(transform)
    expect(w.find('button').exists() || w.find('[data-testid="companion"]').exists()).toBe(false)
  })

  it.each([
    ['listening', 'Listening'],
    ['thinking', 'Thinking'],
    ['working', 'Working'],
    ['paused', 'Paused'],
    ['error', 'Problem'],
    ['done', 'Done'],
  ] as const)('renders the %s state', async (state, text) => {
    const { api, push } = fakeApi()
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    push({ state, rev: 1 })
    await flushPromises()
    const c = w.get('[data-testid="companion"]')
    expect(c.classes()).toContain('st-' + state)
    expect(c.text()).toContain(text)
  })

  it('shows the agent cursor gliding to each action and hides it when the pointer goes', async () => {
    vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] })
    const { api, push } = fakeApi()
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    expect(w.find('[data-testid="agent-cursor"]').exists()).toBe(false)
    push({ state: 'working', pointer: { x: 300, y: 200, action: 'click', seq: 1 } })
    await flushPromises()
    await vi.advanceTimersByTimeAsync(1000)
    const cursor = w.get('[data-testid="agent-cursor"]')
    expect(cursor.attributes('style')).toContain('translate3d(300px, 200px')
    expect(cursor.find('.ripple').exists()).toBe(true)
    push({ state: 'working', pointer: { x: 600, y: 400, action: 'move', seq: 2 } })
    await flushPromises()
    await vi.advanceTimersByTimeAsync(120)
    expect(w.get('[data-testid="agent-cursor"]').attributes('style')).not.toContain('translate3d(600px, 400px')
    await vi.advanceTimersByTimeAsync(1000)
    expect(w.get('[data-testid="agent-cursor"]').attributes('style')).toContain('translate3d(600px, 400px')
    push({ state: 'idle', pointer: null })
    await flushPromises()
    expect(w.find('[data-testid="agent-cursor"]').exists()).toBe(false)
    vi.useRealTimers()
  })

  it('draws circle, arrow, highlight and point, and removes them on clear', async () => {
    const { api, push } = fakeApi()
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    push({
      state: 'working',
      display: [-2560, 0, 2560, 1440],
      drawings: [
        { id: 1, shape: 'circle', x: 100, y: 200, r: 30, label: 'here' },
        { id: 2, shape: 'arrow', x1: 10, y1: 10, x2: 110, y2: 60, label: null },
        { id: 3, shape: 'highlight', x: 20, y: 30, w: 200, h: 100, label: null },
        { id: 4, shape: 'point', x: 640, y: 400, label: null },
      ],
    })
    await flushPromises()
    const svg = w.get('svg')
    expect(svg.attributes('viewBox')).toBe('0 0 2560 1440')
    expect(svg.find('circle[r="30"]').attributes('cx')).toBe('100')
    expect(svg.find('rect').attributes('width')).toBe('200')
    expect(svg.find('line').attributes('x2')).toBe('110')
    expect(svg.find('polyline').exists()).toBe(true)
    expect(svg.find('circle.dot').exists()).toBe(true)
    expect(svg.find('text').text()).toBe('here')
    push({ state: 'paused', drawings: [] })
    await flushPromises()
    expect(w.get('svg').findAll('circle, rect, line')).toHaveLength(0)
  })

  it('shows what the agent said and a problem, in Dutch when the OS is Dutch', async () => {
    const { api, push } = fakeApi({}, 'nl')
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    push({ state: 'error', say: 'ik probeer het', error: 'geen brain' })
    await flushPromises()
    const text = w.get('[data-testid="companion"]').text()
    expect(text).toContain('Probleem')
    expect(text).toContain('ik probeer het')
    expect(text).toContain('geen brain')
  })

  it('draws no markup that could run script or load anything', async () => {
    const { api, push } = fakeApi()
    const w = mount(OverlayApp, { props: { api } })
    await flushPromises()
    push({ state: 'working', drawings: [{ id: 1, shape: 'point', x: 1, y: 1, label: '<img src=x onerror=alert(1)>' }] })
    await flushPromises()
    expect(w.find('img').exists()).toBe(false)
    expect(w.get('text').text()).toContain('<img')
  })
})

describe('PillApp', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())
  const confirm = { confirm_id: 'k1', summary: 'press return (send)', countdown_s: 3 }

  it('is empty without a confirmation, then shows summary and countdown', async () => {
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    expect(w.find('[data-testid="pill"]').exists()).toBe(false)
    push({ confirm, rev: 1 })
    await flushPromises()
    expect(w.text()).toContain('press return (send)')
    expect(w.text()).toContain('Cancels itself in 3 s')
    vi.advanceTimersByTime(1000)
    await flushPromises()
    expect(w.text()).toContain('in 2 s')
  })

  it('asks in the picked language, also when it is picked while the question is open', async () => {
    const { api, push, speak } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm, rev: 1 })
    for (const l of ['nl', 'hi', 'ta'] as const) {
      speak(l)
      await flushPromises()
      expect(w.text()).toContain(tables[l]['pill.title'])
      expect(w.text()).toContain('press return (send)')
      expect(w.get('[data-testid="pill"]').findAll('button').map((b) => b.text())).toContain(tables[l]['pill.cancel'])
    }
  })

  it('Now approves and Cancel denies', async () => {
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm, rev: 1 })
    await flushPromises()
    // A click meant for the app under it (the first second) approves nothing.
    await w.get('[data-action="now"]').trigger('click', { detail: 1 })
    expect(api.confirmAnswer).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1000)
    await w.get('[data-action="now"]').trigger('click', { detail: 1 })
    expect(api.confirmAnswer).toHaveBeenLastCalledWith('k1', true, false)
    await w.get('[data-action="now"]').trigger('click', { detail: 0 }) // Enter on the button
    expect(api.confirmAnswer).toHaveBeenLastCalledWith('k1', true, true)
    await w.get('[data-action="cancel"]').trigger('click', { detail: 1 })
    expect(api.confirmAnswer).toHaveBeenLastCalledWith('k1', false, false)
  })

  it('Esc cancels', async () => {
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm, rev: 1 })
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(api.confirmAnswer).toHaveBeenCalledWith('k1', false, true) // a no counts at once
    w.unmount()
  })

  it('never approves itself: at zero the pill says cancelled and Now is off', async () => {
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm: { ...confirm, countdown_s: 1 }, rev: 1 })
    await flushPromises()
    vi.advanceTimersByTime(1500)
    await flushPromises()
    expect(w.text()).toContain('No answer: cancelled')
    expect(w.get('[data-action="now"]').attributes('disabled')).toBeDefined()
    await w.get('[data-action="now"]').trigger('click')
    expect(api.confirmAnswer).not.toHaveBeenCalled()
  })

  it('is Dutch for a Dutch OS', async () => {
    const { api, push } = fakeApi({}, 'nl')
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm, rev: 1 })
    await flushPromises()
    expect(w.text()).toContain('Open PA wil dit doen')
    expect(w.text()).toContain('Annuleren')
    expect(w.text()).toContain('Nu')
  })
})

describe('PillApp approval card', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())
  const exact = { class: 'not_undoable' as const, action: 'Press Send', target: 'Reply to Ana in Mail', content: 'See you at 3' }
  async function open(over: Partial<typeof exact> | { class: 'undoable' } = {}) {
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm: { confirm_id: 'k2', summary: 'press send', countdown_s: 30, exact: { ...exact, ...over } }, rev: 1 })
    await flushPromises()
    return { api, w }
  }

  it('names the exact action, where and the words, and says it is final', async () => {
    const { w } = await open()
    const card = w.get('[data-testid="approval"]')
    expect(card.attributes('role')).toBe('alertdialog')
    expect(card.text()).toContain("This can't be undone")
    for (const part of ['Press Send', 'Reply to Ana in Mail', 'See you at 3', 'No answer in 30 s means no']) expect(card.text()).toContain(part)
    expect(w.get('[data-action="now"]').text()).toBe('Do it')
  })

  it('shows the new name of a file, the tidy plan and why it asks', async () => {
    const renamed = (await open({ action: 'rename a file. It is outside the folders you named', target: 'tax.pdf in Documents, to zzz.pdf', content: '' })).w
    for (const part of ['zzz.pdf', 'outside the folders you named']) expect(renamed.get('[data-testid="approval"]').text()).toContain(part)
    const plan = 'Move 4 files in Downloads: 2 to Pictures, 1 to Documents, 1 to Music.'
    expect((await open({ action: 'tidy', target: 'Downloads', content: plan })).w.get('.exact.typed').text()).toBe(plan)
  })

  it('keeps line breaks only in the words to type', async () => {
    const { w } = await open()
    expect(w.findAll('.exact').map((x) => x.classes().includes('typed'))).toEqual([false, false, true])
  })

  it('asks a plain question when it can be undone, and stays a pill without details', async () => {
    expect((await open({ class: 'undoable' })).w.text()).toContain('Is this OK?')
    const plain = await open({ class: 'undoable', target: '', content: '' } as never)
    expect(plain.w.find('[data-testid="pill"]').exists()).toBe(true)
  })

  it('shows long words whole, in a part that scrolls with the keyboard', async () => {
    const long = 'word '.repeat(80).trim()
    const { w } = await open({ content: long })
    const part = w.get('.exact.scrolls')
    expect(part.text()).toBe(long)
    expect(part.attributes('tabindex')).toBe('0')
  })
})

describe('PillApp consent', () => {
  it('the first-frame consent of a real run uses Accept and its own title', async () => {
    vi.useFakeTimers()
    const { api, push } = fakeApi()
    const w = mount(PillApp, { props: { api } })
    await flushPromises()
    push({ confirm: { confirm_id: 'consent', summary: 'Open PA sends your screen to Anthropic', countdown_s: 60 }, rev: 1 })
    await flushPromises()
    expect(w.text()).toContain('Open PA asks before sending your screen')
    expect(w.get('[data-action="now"]').text()).toBe('Accept')
    vi.advanceTimersByTime(1000)
    await w.get('[data-action="now"]').trigger('click', { detail: 1 })
    expect(api.confirmAnswer).toHaveBeenCalledWith('consent', true, false)
    vi.useRealTimers()
  })
})
