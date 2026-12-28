import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
// @ts-expect-error node's own types are not installed here
import { readFileSync } from 'node:fs'
import type { Api } from '../src/api'
import HistoryView from '../src/components/HistoryView.vue'
import { setLang, tables } from '../src/i18n'
import { emptyReceipts, type Receipt, type ReceiptLine, type ReceiptsModel, type UndoReport, type Lang } from '../src/types'
import ReceiptApp from '../src/undo/ReceiptApp.vue'
import { age, ai, askKey, cost, ending, headline, isStamped, kept, sent } from '../src/undo/words'
import { mockApi } from './fixtures'

const line = (over: Partial<ReceiptLine> = {}): ReceiptLine => ({ text: 'Typed 6 characters into Title in Notes', state: 'done', can_undo: true, approved: false, ...over })
const receipt = (over: Partial<Receipt> = {}): Receipt => {
  const lines = over.lines ?? [line(), line({ text: 'Set Done in Notes' })]
  return { task: 't1', request: 'fill in the note', outcome: 'finished', provider: 'Claude', local: false, sent: { requests: 1, screenshots: 2 }, started: 1798354209, can_undo: lines.filter((l) => l.can_undo).length, ...over, lines }
}
const report = (over: Partial<UndoReport> = {}): UndoReport => ({ task: 't1', undone: 0, stopped: false, rows: [], ...over })
const row = (outcome: UndoReport['rows'][0]['outcome'], over = {}) => ({ action: 'a', kind: 'ui.text', outcome, ...over })

describe('what was sent', () => {
  it('is said in the language of the app', () => {
    const r = receipt({ sent: { requests: 4, screenshots: 1 } })
    setLang('en')
    expect(sent(r)).toBe('4 requests, 1 screenshot')
    setLang('hi')
    expect(sent(r)).toBe('अनुरोध: 4, स्क्रीनशॉट: 1')
  })
})

describe('the cost', () => {
  it('is the number of the service, or says there is none', () => {
    setLang('en')
    const say = (usd: number, reported: number, plan: number, unknown: number) => cost(receipt({ cost: { usd, reported, plan, unknown } }))
    expect(say(0.0012, 2, 0, 0)).toBe('$0.0012, reported by the AI service')
    expect(say(0, 2, 0, 0)).toBe('Free, reported by the AI service')
    expect(say(0, 0, 0, 3)).toBe('Not reported by the AI service')
    expect(say(0.5, 1, 0, 2)).toBe('$0.50, reported by the AI service; requests with no price reported: 2')
    expect(say(0, 0, 2, 0)).toBe('Requests counted toward your plan: 2')
    expect(cost(receipt())).toBeNull()
  })
})

async function open(model: Partial<ReceiptsModel>, over: Record<string, unknown> = {}) {
  let push: (m: ReceiptsModel) => void = () => {}
  let speak: (l: Lang) => void = () => {}
  const api = {
    boot: vi.fn(async () => ({ lang: 'en' })),
    onLanguage: vi.fn(async (f: (l: Lang) => void) => ((speak = f), () => {})),
    receiptsModel: vi.fn(async () => ({ ...emptyReceipts, available: true, rev: 1, ...model })),
    onReceipts: vi.fn(async (f: (m: ReceiptsModel) => void) => {
      push = f
      return () => {}
    }),
    receiptAction: vi.fn(async () => {}),
    fitCard: vi.fn(async () => {}),
    ...over,
  } as unknown as Api
  const w = mount(ReceiptApp, { props: { api }, attachTo: document.body })
  await flushPromises()
  const button = (a: string) => w.get(`[data-action="${a}"]`)
  return { api, w, button, speak: async (l: Lang) => { speak(l); await flushPromises() }, push: async (m: Partial<ReceiptsModel>) => { push({ ...emptyReceipts, available: true, rev: 2, ...m }); await flushPromises() } }
}

beforeEach(() => {
  setLang('en')
  document.body.innerHTML = ''
})

describe('the receipt', () => {
  it('changes its language while it is open', async () => {
    const { w, speak } = await open({ receipt: receipt({ lines: [line({ can_undo: false })] }) })
    expect(w.text()).toContain("Can't be undone")
    for (const l of ['nl', 'hi', 'ta'] as const) {
      await speak(l)
      expect(w.text()).toContain(tables[l]['receipt.mark.fixed'])
      expect(document.documentElement.lang).toBe(l)
    }
  })
  it('says what changed, what AI it was and what was sent', async () => {
    const { w } = await open({ receipt: receipt({ lines: [line({ approved: true }), line({ can_undo: false }), line({ state: 'unclear', can_undo: false }), line({ state: 'not done', can_undo: false })] }) })
    const items = w.findAll('.lines li').map((l) => l.text())
    expect(items[0]).toContain('Done')
    expect(items[0]).toContain('You said yes')
    expect(items[1]).toContain("Can't be undone")
    expect(items[2]).toContain('Not sure. Please check.')
    expect(items[3]).toContain('Not done')
    expect(w.get('dl').text()).toContain('Claude')
    expect(w.get('dl').text()).toContain('1 request, 2 screenshots')
  })

  it('saves as a file only after it said what the file holds', async () => {
    const receiptSave = vi.fn(async () => 'Open PA receipt 2026-12-27 18.30.txt')
    const file = { name: 'x.txt', text: 'secret-free', holds: ['text', 'files'] as ('text' | 'files')[] }
    const { w, button, push } = await open({ receipt: receipt({ file }) }, { receiptSave })
    await button('save').trigger('click')
    expect(w.get('#save-ask').text()).toContain('your own words and names of your files')
    await button('save-no').trigger('click')
    expect(receiptSave).not.toHaveBeenCalled()
    await button('save').trigger('click')
    await button('save-yes').trigger('click')
    await flushPromises()
    expect(receiptSave).toHaveBeenCalledOnce()
    expect(w.get('#save-said').text()).toBe('Saved in Downloads: Open PA receipt 2026-12-27 18.30.txt')
    await push({ receipt: receipt() })
    expect(w.find('[data-action="save"]').exists()).toBe(false) // an older brain
  })

  it('sends one fixed word per button, and is described to a screen reader', async () => {
    const { api, w, button } = await open({ receipt: receipt() })
    expect(w.get('[role="status"]').text()).toBe('Receipt. 2 changes. 2 can be undone.')
    for (const a of ['last', 'all', 'close'] as const) {
      await button(a).trigger('click')
      expect(api.receiptAction).toHaveBeenLastCalledWith(a)
    }
    expect(button('close').attributes('aria-label')).toBe('Close the receipt')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(api.receiptAction).toHaveBeenCalledTimes(4)
  })

  it.each([
    ['final', "The last change can't be undone."],
    ['unclear', "We can't tell if the last change happened."],
  ] as const)('turns Undo last off with the reason when the newest change is %s', async (blocked, why) => {
    const { w, button } = await open({ receipt: receipt(), blocked })
    expect(button('last').attributes('disabled')).toBeDefined()
    expect(w.get('#' + button('last').attributes('aria-describedby')).text()).toBe(why)
    expect(button('all').attributes('disabled')).toBeUndefined()
  })

  it('stamps only when every change that was made is undone', async () => {
    const undone = line({ state: 'undone', can_undo: false })
    expect(isStamped(receipt({ lines: [undone, line({ state: 'not done', can_undo: false })] }))).toBe(true)
    for (const other of [line({ can_undo: false }), line({ state: 'unclear', can_undo: false }), line()])
      expect(isStamped(receipt({ lines: [undone, other] }))).toBe(false)
    expect(isStamped(receipt({ lines: [] }))).toBe(false)
    const { w } = await open({ receipt: receipt({ lines: [undone] }) })
    expect(w.get('.stamp').text()).toBe('UNDONE')
    expect(w.find('[data-action="last"]').exists()).toBe(false)
  })

  it('shows the newest six lines and opens the rest', async () => {
    const lines = Array.from({ length: 9 }, (_, i) => line({ text: `change ${i + 1}` }))
    const { w } = await open({ receipt: receipt({ lines }) })
    expect(w.findAll('.lines li')).toHaveLength(6)
    expect(w.get('.lines').text()).toContain('change 9')
    await w.get('button.link').trigger('click')
    expect(w.findAll('.lines li')).toHaveLength(9)
    expect(w.get('.lines').attributes('tabindex')).toBe('0')
  })

  it('shows a running undo with Stop, and Esc does not hide it', async () => {
    const { api, w, button } = await open({ receipt: receipt(), working: 'everything' })
    expect(w.text()).toContain('Undoing everything')
    expect(w.find('[data-action="all"]').exists()).toBe(false)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(api.receiptAction).not.toHaveBeenCalled()
    await button('stop').trigger('click')
    expect(api.receiptAction).toHaveBeenCalledWith('stop')
  })

  it('says why nothing started, and what an undo without an answer means', async () => {
    const { w, button, push } = await open({ receipt: receipt() }, { receiptAction: vi.fn(async () => { throw { code: 'busy', detail: null } }) })
    await button('all').trigger('click')
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toContain('Open PA is busy')
    await push({ receipt: receipt(), problem: { code: 'no_answer', detail: null } })
    expect(w.get('[data-testid="problem"]').text()).toBe('No answer came back. Check your apps to see what was undone.')
    expect(w.get('[role="status"]').text()).toContain('No answer came back')
  })

  it('shows both versions of something that changed since, as text only', async () => {
    const { w } = await open({ receipt: receipt(), report: report({ undone: 1, stopped: true, rows: [row('undone'), row('conflict', { reason: 'It changed since.', ours: 'Hi Ana', now: '<img src=x>' })] }) })
    expect(w.get('[data-testid="headline"]').text()).toBe('1 change undone. 1 left as it is.')
    expect(w.get('.box').text()).toContain('There now (kept)<img src=x>')
    expect(w.get('.box').text()).toContain('From Open PAHi Ana')
    expect(w.find('img').exists()).toBe(false)
  })

  it('is Dutch for a Dutch OS', async () => {
    const { w } = await open({ receipt: receipt() }, { boot: vi.fn(async () => ({ lang: 'nl' })) })
    expect(w.text()).toContain('Alles ongedaan maken')
  })
})

// jsdom has no layout, so this only holds the rules in place (OPA-sec-56).
describe('a question higher than the screen', () => {
  it('keeps what it is about and its buttons in view while the rest scrolls', () => {
    const css: string = readFileSync('src/style.css', 'utf8')
    expect(css).toMatch(/\.pill-room h1, \.pill-room h2 \{ position: sticky; top: 0;/)
    expect(css).toMatch(/\.pill-room \.row, \.pill-room \.buttons \{ position: sticky; bottom: 0;/)
  })
})

describe('a task that was cut off', () => {
  it('comes first and asks to undo or keep', async () => {
    const { api, w, button } = await open({ interrupted: [receipt({ request: 'rename my files' }), receipt()], receipt: receipt() })
    expect(w.find('[data-testid="receipt"]').exists()).toBe(false)
    expect(w.text()).toContain('This task was cut off')
    expect(w.text()).toContain('rename my files')
    expect(w.text()).toContain('1 more')
    await button('interrupted').trigger('click')
    expect(api.receiptAction).toHaveBeenLastCalledWith('interrupted')
    await button('keep').trigger('click')
    expect(api.receiptAction).toHaveBeenLastCalledWith('keep')
  })

  it('offers Start again only when the brain does, and says first what may be done twice', async () => {
    const no = await open({ interrupted: [receipt()] })
    expect(no.w.find('[data-action="again"]').exists()).toBe(false)
    const lines = [line({ state: 'unclear', can_undo: false }), line({ state: 'unclear', text: 'Set Done in Notes' })]
    const { api, w, button } = await open({ interrupted: [receipt({ again: true, lines })] })
    expect(w.get('[data-testid="maybe"]').text()).toContain('Typed 6 characters into Title in Notes (and 1 more). If you start again, Open PA asks')
    expect(api.receiptAction).not.toHaveBeenCalled()
    await button('again').trigger('click')
    expect(api.receiptAction).toHaveBeenLastCalledWith('again')
  })
})

describe('the history page', () => {
  it('opens the receipt and starts the demo without a login, or says why not', async () => {
    const { api } = mockApi({ undoOpen: vi.fn(async (demo: boolean) => { if (!demo) throw { code: 'no_receipt', detail: null } }) })
    const w = mount(HistoryView, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="undo-demo"]').trigger('click')
    expect(api.undoOpen).toHaveBeenCalledWith(true)
    await w.get('[data-testid="undo-show"]').trigger('click')
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toBe('There is no receipt yet.')
  })
})

describe('the words', () => {
  it.each([
    [report(), 'There was nothing to undo.'],
    [report({ undone: 2 }), '2 changes undone.'],
    [report({ undone: 1, stopped: true }), '1 change undone. Not everything went back.'],
    [report({ rows: [row('unknown')] }), "We can't tell if this was undone."],
    [report({ rows: [row('unknown'), row('unknown')] }), "We can't tell if these were undone."],
    [report({ stopped: true, rows: [row('not_possible')] }), "The last change can't be undone."],
    [report({ rows: [row('not_possible')] }), "This can't be undone."],
    [report({ rows: [row('not_possible'), row('not_possible')] }), 'None of this can be undone.'],
    [report({ rows: [row('conflict'), row('conflict'), row('unknown'), row('not_possible')] }), "Nothing was undone. 2 left as they are. 1 not sure. 1 can't be undone."],
  ])('headline %#', (r, want) => expect(headline(r)).toBe(want))

  it('says the same reason once and names values plainly', () => {
    const r = report({ rows: [row('conflict', { reason: 'Gone.' }), row('conflict', { reason: 'Gone.' }), row('conflict', { kind: 'ui.open', ours: true, now: false }), row('conflict', { ours: '', now: true })] })
    expect(kept(r)).toEqual([
      { why: 'Gone.', ours: null, now: null, times: 2 },
      { why: 'It changed since.', ours: 'Open', now: 'Closed', times: 1 },
      { why: 'It changed since.', ours: '(empty)', now: 'On', times: 1 },
    ])
  })

  it('never claims more about AI and sending than was counted', () => {
    expect(ai(receipt({ provider: 'no AI' }))).toBe('No AI used')
    expect(ai(receipt({ provider: 'Ollama', local: true }))).toBe('Ollama, on this computer')
    expect(sent(receipt({ local: true }))).toBe('Nothing was sent to an AI service')
    expect(sent(receipt({ sent: null }))).toBe('Not counted, the task was cut off')
    expect(sent(receipt({ sent: { requests: 0 } }))).toBe('Nothing')
    expect(ending(receipt({ outcome: 'interrupted' }))).toBe('Cut off before the end.')
    expect(ending(receipt({ outcome: 'paused' }))).toContain('Paused')
    expect(ending(receipt({ outcome: 'not recorded' }))).toBe('How it ended was not saved.')
    // Nobody wrote it down: that is not "No AI used".
    expect(ai(receipt({ provider: 'not known' }))).toBe('Not known')
    const two = receipt({ provider: 'OpenAI and the pointer server x', sent: { requests: 1, 'live sessions': 2 } })
    expect([ai(two), sent(two)]).toEqual(['OpenAI and the pointer server x', '2 live sessions, 1 request'])
    expect(ending(receipt())).toBeNull()
  })
})

describe('the undo shortcut', () => {
  const press = async (key: string, over = {}) => {
    const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...over })
    ;(document.activeElement ?? document.body).dispatchEvent(e)
    await flushPromises()
    return e
  }
  const asked = (r = receipt(), over = {}) => open({ asking: 'shown', receipt: r, ...over })

  it('shows what would be undone, and Enter or a click is the yes', async () => {
    const { api, w, button } = await asked(receipt({ lines: [line(), line(), line({ can_undo: false })] }))
    expect(w.get('[data-testid="asks"]').text()).toBe('Undo this?')
    expect(w.text()).toContain("1 change can't be undone and stays.")
    expect(w.get('[role="status"]').text()).toBe('Undo this? fill in the note. Enter undoes, Esc keeps.')
    expect(button('asked').text()).toBe('Undo 2 changes')
    expect(document.activeElement).toBe(document.body)
    await press('Enter')
    expect(api.receiptAction).toHaveBeenLastCalledWith('asked')
    await button('asked').trigger('click')
    expect(api.receiptAction).toHaveBeenCalledTimes(2)
  })

  it('never takes a held Enter, a shortcut or anything typed for a yes', async () => {
    const { api } = await asked()
    for (const [key, over] of [['Enter', { repeat: true }], ['Enter', { ctrlKey: true }], ['Enter', { shiftKey: true }],
      ['Backspace', { ctrlKey: true, altKey: true, shiftKey: true }], ['Backspace', { repeat: true }], ['Shift', {}], ['Control', {}], ['z', { ctrlKey: true }]] as const) {
      expect((await press(key, over)).defaultPrevented, key).toBe(true)
      expect(api.receiptAction).not.toHaveBeenCalled()
    }
    for (const key of ['a', ' ', 'Z', 'Backspace', 'ArrowDown', 'F5', 'Escape']) {
      await press(key)
      expect(api.receiptAction).toHaveBeenLastCalledWith('close')
    }
    expect(api.receiptAction).not.toHaveBeenCalledWith('asked')
  })

  it('after Tab, Enter and Space press the button Tab went to', () => {
    const k = (key: string, over = {}) => ({ key, repeat: false, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, ...over })
    expect(askKey(k('Tab'), false)).toBe('pass')
    expect(askKey(k('Enter'), true)).toBe('pass')
    expect(askKey(k(' '), true)).toBe('pass')
    expect(askKey(k('Enter', { repeat: true }), true)).toBe('nothing')
    expect(askKey(k(' ', { repeat: true }), true)).toBe('nothing')
  })

  it('a yes that came too soon changes nothing and shows no error', async () => {
    const { w } = await asked()
    expect(w.find('[role="alert"]').exists()).toBe(false)
    const early = await open({ asking: 'shown', receipt: receipt() }, { receiptAction: vi.fn(async () => { throw { code: 'generic', detail: null } }) })
    await press('Enter')
    expect(early.w.find('[role="alert"]').exists()).toBe(false)
    expect(early.w.find('[data-action="asked"]').exists()).toBe(true)
  })

  it('offers no yes for a change that is final, and says why there is nothing', async () => {
    const { w } = await asked(receipt({ lines: [line({ can_undo: false })] }))
    expect(w.get('[data-testid="asks"]').text()).toBe("This can't be undone.")
    expect(w.find('[data-action="asked"]').exists()).toBe(false)
    expect((await open({ problem: { code: 'no_preview', detail: null } })).w.text()).toContain('Nothing was undone.')
  })

  it('teaches the words and the keys that work, and tells how old it is', async () => {
    expect((await open({ receipt: receipt(), keys: 'Ctrl+Alt+Shift+Backspace' })).w.text()).toContain('Later: say “roll back the last task” or press Ctrl+Alt+Shift+Backspace.')
    expect((await open({ receipt: receipt() })).w.text()).toContain('Later: say “roll back the last task”.')
    expect([0, 59, 60, 7200, 200_000].map((s) => age(1000, 1000 + s))).toEqual(['Just now', 'Just now', '1 minute ago', '2 hours ago', '2 days ago'])
  })

  it('teaches the same words as the Mac app', () => {
    const swift: string = readFileSync('../../../app/Sources/OpenPAApp/ReceiptModel.swift', 'utf8')
    const phrase = /static let clearPhrase = "([^"]+)"/.exec(swift)![1]
    expect([tables.en['undo.phrase'], tables.nl['undo.phrase']]).toEqual([phrase, phrase])
  })
})
