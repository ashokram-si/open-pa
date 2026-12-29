import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/App.vue'
import type { Api } from '../src/api'
import HistoryView from '../src/components/HistoryView.vue'
import NewVersion from '../src/components/NewVersion.vue'
import OnboardingView from '../src/components/OnboardingView.vue'
import SettingsView from '../src/components/SettingsView.vue'
import ShareView from '../src/components/ShareView.vue'
import TalkButton from '../src/components/TalkButton.vue'
import { dayGroup, filterEntries, groupEntries } from '../src/history'
import { setLang } from '../src/i18n'
import { comboFromEvent, displayCombo } from '../src/shortcut'
import { emptyAi, emptyReceipts, type AiRoute, type BrainStatus, type HistoryEntry } from '../src/types'
import { aiView, mockApi, route, view } from './fixtures'

const brain: BrainStatus = { state: 'started' }

beforeEach(() => setLang('en'))

const ev = (key: string, mods: Partial<Record<'ctrlKey' | 'altKey' | 'shiftKey' | 'metaKey', boolean>> = {}) => ({
  key, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false, ...mods,
})

describe('shortcut recorder', () => {
  it('turns key events into the text the backend validates', () => {
    expect(comboFromEvent(ev(' ', { ctrlKey: true }))).toBe('ctrl+space')
    expect(comboFromEvent(ev(' ', { ctrlKey: true, shiftKey: true }))).toBe('ctrl+shift+space')
    expect(comboFromEvent(ev('K', { metaKey: true }))).toBe('meta+k')
    expect(comboFromEvent(ev('F5', { altKey: true }))).toBe('alt+f5')
    expect(comboFromEvent(ev('ArrowUp', { ctrlKey: true }))).toBe('ctrl+up')
  })
  it('ignores a lone modifier, a bare key and an unknown key', () => {
    expect(comboFromEvent(ev('Control', { ctrlKey: true }))).toBeNull()
    expect(comboFromEvent(ev('a'))).toBeNull()
    expect(comboFromEvent(ev('Dead', { ctrlKey: true }))).toBeNull()
    expect(displayCombo('ctrl+shift+space')).toBe('Ctrl+Shift+Space')
  })
})

describe('history helpers', () => {
  const e = (text: string, ms: number): HistoryEntry => ({ uid: text, text, mode: 'dry-run', app: null, state: 'done', started_ms: ms, lines: [], error: null })
  const now = new Date(2026, 11, 17, 12, 0, 0)
  it('groups by day and filters by text', () => {
    const today = now.getTime() - 3_600_000
    const yesterday = new Date(2026, 11, 16, 9).getTime()
    const old = new Date(2026, 10, 1).getTime()
    expect(dayGroup(today, now)).toBe('today')
    expect(dayGroup(yesterday, now)).toBe('yesterday')
    expect(dayGroup(old, now)).toBe('earlier')
    const all = [e('open mail', today), e('Write a Report', yesterday), e('old', old)]
    expect(groupEntries(all, now).map(([g, l]) => [g, l.length])).toEqual([['today', 1], ['yesterday', 1], ['earlier', 1]])
    expect(filterEntries(all, ' report ').map((x) => x.text)).toEqual(['Write a Report'])
    expect(filterEntries(all, '')).toHaveLength(3)
  })
})

describe('TalkButton', () => {
  it('opens on press and closes on release, once each', async () => {
    const { api } = mockApi()
    const w = mount(TalkButton, { props: { api, view: view() } })
    const b = w.get('[data-testid="talk"]')
    await b.trigger('pointerdown')
    await b.trigger('pointerdown')
    expect(api.pttPress).toHaveBeenCalledTimes(1)
    expect(b.text()).toContain('Listening')
    await b.trigger('pointerup')
    await b.trigger('pointerleave')
    expect(api.pttRelease).toHaveBeenCalledTimes(1)
  })
  it('says the shortcut, or why it could not be registered', () => {
    const { api } = mockApi()
    expect(mount(TalkButton, { props: { api, view: view() } }).get('[data-testid="talk-hint"]').text()).toContain('Hold Ctrl+Space anywhere')
    expect(mount(TalkButton, { props: { api, view: view({ hotkey: { state: 'failed', detail: 'in use' } }) } }).text()).toContain('in use')
  })
  it('reports a microphone that would not open and stays released', async () => {
    const { api } = mockApi({ pttPress: vi.fn(async () => { throw { code: 'mic', detail: 'no microphone found' } }) })
    const w = mount(TalkButton, { props: { api, view: view() } })
    await w.get('[data-testid="talk"]').trigger('pointerdown')
    await flushPromises()
    expect(w.emitted('error')![0]).toEqual(['error.mic', 'no microphone found'])
    await w.get('[data-testid="talk"]').trigger('pointerup')
    expect(api.pttRelease).not.toHaveBeenCalled()
  })
})

describe('SettingsView', () => {
  const mountIt = (over: Record<string, unknown> = {}, v = view()) => {
    const m = mockApi(over)
    return { ...m, w: mount(SettingsView, { props: { api: m.api, view: v, ai: aiView(), brain } }) }
  }

  it('a note without an app holds in every app', async () => {
    const { api, w } = mountIt()
    await flushPromises()
    await w.get(`input[aria-label="App name (empty: every app)"]`).setValue(' ')
    await w.get('input[aria-label="Note"]').setValue('Use UK spelling')
    await w.get('[data-testid="note-add"]').trigger('click')
    expect(api.notes).toHaveBeenLastCalledWith('add', '*', 'Use UK spelling')
  })

  it('saves the names and words to expect', async () => {
    const { api, w } = mountIt()
    await w.get('#words').setValue(' Priya, Kubernetes ')
    expect(api.settingsSet).toHaveBeenLastCalledWith({ stt_words: 'Priya, Kubernetes' })
  })

  it('records a new talk shortcut from the next key combination', async () => {
    const { api, w } = mountIt()
    await w.get('[data-testid="record"]').trigger('click')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', ctrlKey: true, shiftKey: true, cancelable: true }))
    await flushPromises()
    expect(api.settingsSet).toHaveBeenCalledWith({ talk_shortcut: 'ctrl+shift+space' })
    w.unmount()
  })

  it('records, turns off and restores the undo shortcut, and never mixes it up with the talk one', async () => {
    const { api } = mockApi()
    const w = mount(SettingsView, { props: { api, view: view({ undo_hotkey: { state: 'failed', detail: 'in use' } }), ai: aiView(), brain: { state: 'connected' } } })
    await w.get('[data-testid="record-undo"]').trigger('click')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'F9', ctrlKey: true }))
    expect(api.settingsSet).toHaveBeenLastCalledWith({ undo_shortcut: 'ctrl+f9' })
    await w.get('[data-testid="undo-off"]').trigger('click')
    expect(api.settingsSet).toHaveBeenLastCalledWith({ undo_shortcut: '' })
    expect(w.text()).toContain('This shortcut does not work: in use.')
    const off = mount(SettingsView, { props: { api, view: view({ undo_hotkey: { state: 'off' }, undo_display: '' }), ai: aiView(), brain: { state: 'connected' } } })
    expect(off.get('[data-testid="undo-key"]').text()).toBe('Off')
    expect(off.find('[data-testid="undo-off"]').exists()).toBe(false)
  })
  it('Esc cancels recording and changes nothing', async () => {
    const { api, w } = mountIt()
    await w.get('[data-testid="record"]').trigger('click')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    await flushPromises()
    expect(api.settingsSet).not.toHaveBeenCalled()
    w.unmount()
  })

  it('spoken replies are off by default and turn on with a speed', async () => {
    const { api, w } = mountIt()
    const box = w.findAll('input[type="checkbox"]').find((c) => c.element.closest('label')?.textContent?.includes('Speak answers'))!
    expect((box.element as HTMLInputElement).checked).toBe(false)
    expect(w.find('input[type="range"]').exists()).toBe(false)
    await box.setValue(true)
    expect(api.settingsSet).toHaveBeenCalledWith({ voice_on: true })
    const on = mount(SettingsView, { props: { api, view: view({}, { voice_on: true }), ai: aiView(), brain } })
    expect(on.find('input[type="range"]').exists()).toBe(true)
  })

  it('says where the voice goes', () => {
    const m = mockApi()
    const w = mount(SettingsView, { props: { api: m.api, view: view(), ai: emptyAi, brain } })
    expect(w.get('[data-testid="stt-note"]').text()).toContain('speech service')
    const local = mountIt({}, view({ voice_local: true }, { stt: 'parakeet:v3' }))
    expect(local.w.get('[data-testid="stt-note"]').text()).toContain('stays on this computer')
  })

  it('lists on-device models, downloads with progress and cancels', async () => {
    const { api, handlers, w } = mountIt()
    await flushPromises()
    expect(w.get('[data-model="parakeet:v3"]').text()).toContain('Not downloaded')
    expect(w.get('[data-model="whisper:small"]').text()).toContain('Ready')
    await w.get('[data-model="parakeet:v3"] [data-action="download"]').trigger('click')
    expect(api.speechInstall).toHaveBeenCalledWith('parakeet:v3')
    ;(handlers.speech as (p: unknown) => void)({ model: 'parakeet:v3', state: 'progress', fraction: 0.42 })
    await flushPromises()
    expect(w.get('[data-model="parakeet:v3"]').text()).toContain('Downloading 42 %')
    await w.get('[data-model="parakeet:v3"] [data-action="cancel"]').trigger('click')
    expect(api.speechCancel).toHaveBeenCalled()
    ;(handlers.speech as (p: unknown) => void)({ model: 'parakeet:v3', state: 'error', detail: 'cancelled' })
    await flushPromises()
    expect(w.text()).toContain('cancelled')
  })

  it('says when the brain cannot run local speech models', async () => {
    const { w } = mountIt({ speechStatus: vi.fn(async () => ({ runtime: { state: 'needs-runtime' }, models: [] })) })
    await flushPromises()
    expect(w.text()).toContain('speech runtime is not installed')
  })

  it.each([
    ['needs-vc-runtime', 'Microsoft Visual C++ runtime'],
    ['blocked', 'Windows blocked'],
    ['broken', 'could not start'],
  ])('speech engine %s: says so, offers typing and no download', async (state, words) => {
    const { w } = mountIt({ speechStatus: vi.fn(async () => ({ runtime: { state }, models: [['whisper:small', false]] })) as never })
    await flushPromises()
    const said = w.get('[data-testid="speech-problem"]').text()
    expect(said).toContain(words)
    expect(said).toContain('you can type'.slice(4))
    expect(w.find('[data-action="download"]').exists()).toBe(false)
  })

  it('says before the first download that numpy comes from PyPI, and not after it', async () => {
    for (const ready of [false, true]) {
      const { w } = mountIt({ speechStatus: vi.fn(async () => ({ runtime: { state: 'ready' }, models: [['whisper:small', ready]] })) as never })
      await flushPromises()
      const said = w.find('[data-testid="speech-first"]')
      expect(said.exists()).toBe(!ready)
      if (!ready) expect(said.text()).toContain('pypi.org')
    }
  })

  it('shows the size before a download', async () => {
    const { w } = mountIt()
    await flushPromises()
    expect(w.get('[data-model="parakeet:v3"]').text()).toContain('670 MB')
  })

  it('app notes: add and remove go to the brain, the app never stores them', async () => {
    const { api, w } = mountIt({
      notes: vi.fn(async (a: string) => ({ ok: true, error: null, app: 'Mail', apps: a === 'remove' ? {} : { Mail: ['Sign with Best'] }, enabled: true })),
    })
    await flushPromises()
    const inputs = w.findAll('.row2 input[type="text"]')
    await inputs[0]!.setValue('Mail')
    await inputs[1]!.setValue('Sign with Best')
    await w.get('[data-testid="note-add"]').trigger('click')
    await flushPromises()
    expect(api.notes).toHaveBeenCalledWith('add', 'Mail', 'Sign with Best')
    expect(w.get('[data-testid="notes"]').text()).toContain('Sign with Best')
  })

  it('apps never touched: the user adds and removes their own, never a password manager', async () => {
    const { api, w } = mountIt({ listApps: vi.fn(async () => [{ name: 'Bank', pid: 1 }, { name: 'Mail', pid: 2 }]) }, view({}, { never_touch: ['Mail'] }))
    await flushPromises()
    expect(w.get('[data-testid="never-always"]').text()).toContain('Bitwarden')
    expect(w.get('[data-testid="never-list"]').findAll('button')).toHaveLength(1)
    expect(w.get('[data-testid="never-pick"]').findAll('option').map((o) => o.text())).toEqual(['Choose a running app', 'Bank'])
    await w.get('[data-testid="never-pick"]').setValue('Bank')
    await w.get('[data-testid="never-add"]').trigger('click')
    expect(api.settingsSet).toHaveBeenCalledWith({ never_touch: ['Mail', 'Bank'] })
    await w.get('[aria-label="Remove Mail from the list"]').trigger('click')
    expect(api.settingsSet).toHaveBeenLastCalledWith({ never_touch: [] })
  })

  it('a list that cannot be read: says so, and only a new list goes on', async () => {
    const { api, w } = mountIt({}, view({ never_touch_unread: true }))
    await flushPromises()
    expect(w.get('[data-testid="never-unread"]').text()).toContain("can't be read")
    expect(w.find('[data-testid="never-add"]').exists()).toBe(false)
    await w.get('[data-testid="never-new"]').trigger('click')
    expect(api.settingsSet).toHaveBeenCalledWith({ never_touch: [] })
  })

  it('a notification while away: off by default, one switch', async () => {
    const { api, w } = mountIt()
    expect(w.get<HTMLInputElement>('[data-testid="tell-away"]').element.checked).toBe(false)
    await w.get('[data-testid="tell-away"]').setValue(true)
    expect(api.settingsSet).toHaveBeenCalledWith({ away_notices: true })
  })

  it('a new version: off by default, then one line with the address and Later', async () => {
    const { api, w } = mountIt()
    expect(w.get<HTMLInputElement>('[data-testid="tell-version"]').element.checked).toBe(false)
    await w.get('[data-testid="tell-version"]').setValue(true)
    expect(api.settingsSet).toHaveBeenCalledWith({ tell_new_version: true })

    const found = { version: '0.4.0', url: 'https://github.com/ashokram-si/open-pa/releases/tag/v0.4.0' }
    const { api: line } = mockApi({ newVersion: vi.fn(async () => found) })
    const n = mount(NewVersion, { props: { api: line, on: false } })
    await flushPromises()
    expect(line.newVersion).not.toHaveBeenCalled()
    await n.setProps({ on: true })
    await flushPromises()
    expect(n.get('[data-testid="new-version"]').text()).toContain('github.com/ashokram-si/open-pa/releases/tag/v0.4.0')
    expect(n.find('a').exists()).toBe(false)
    await n.get('[data-testid="version-later"]').trigger('click')
    expect(line.settingsSet).toHaveBeenCalledWith({ version_seen: '0.4.0' })
    expect(n.find('[data-testid="new-version"]').exists()).toBe(false)
    n.unmount()
  })

  it('a refused setting shows the reason', async () => {
    const { w } = mountIt({ settingsSet: vi.fn(async () => { throw 'unknown talk shortcut' }) })
    await w.get('#lang').setValue('nl')
    await flushPromises()
    expect(w.get('[data-testid="settings-message"]').text()).toContain('unknown talk shortcut')
  })

  it('is Dutch for a Dutch UI', () => {
    setLang('nl')
    const { w } = mountIt()
    expect(w.text()).toContain('Spreeksneltoets')
    expect(w.text()).toContain('Antwoorden hardop uitspreken')
  })
})

describe('HistoryView', () => {
  const entry = (over: Partial<HistoryEntry>): HistoryEntry => ({ uid: 'a', text: 'open mail', mode: 'dry-run', app: null, state: 'done', started_ms: Date.now(), lines: ['c1 ok=true'], error: null, ...over })

  it('lists, searches, shows what happened, runs again and clears', async () => {
    const m = mockApi({ historyList: vi.fn(async () => [entry({}), entry({ uid: 'b', text: 'write report', lines: [], error: 'boom', state: 'failed' })]) })
    const w = mount(HistoryView, { props: { api: m.api } })
    await flushPromises()
    expect(w.findAll('.row')).toHaveLength(2)
    await w.get('input[type="search"]').setValue('report')
    expect(w.findAll('.row')).toHaveLength(1)
    await w.get('[data-uid="b"]').trigger('click')
    expect(w.get('[data-testid="history-detail"]').text()).toContain('boom')
    await w.get('input[type="search"]').setValue('')
    await w.get('[data-uid="a"]').trigger('click')
    expect(w.get('[data-testid="history-detail"]').text()).toContain('c1 ok=true')
    await w.findAll('button').find((b) => b.text() === 'Run again')!.trigger('click')
    expect(w.emitted('again')![0]![0]).toMatchObject({ text: 'open mail' })
    await w.get('[data-testid="history-clear"]').trigger('click')
    expect(m.api.historyClear).toHaveBeenCalled()
  })

  it('names a spoken request that was never heard', async () => {
    const m = mockApi({ historyList: vi.fn(async () => [entry({ text: '' })]) })
    const w = mount(HistoryView, { props: { api: m.api } })
    await flushPromises()
    expect(w.get('.row').text()).toContain('Spoken request')
  })
})

describe('ShareView', () => {
  it('names every company that is on and allowed, and accepts', async () => {
    const m = mockApi()
    const v = view({}, { consent_given: false })
    const w = mount(ShareView, { props: { api: m.api, view: v, ai: aiView() } })
    expect(w.text()).toContain('OpenRouter, and the company that runs the model')
    await w.get('[data-testid="accept"]').trigger('click')
    await flushPromises()
    expect(m.api.acceptConsent).toHaveBeenCalled()
    expect(w.emitted('accepted')).toHaveLength(1)
  })
  it('says no one before a yes, and that a local AI sends nothing', () => {
    const show = (r: AiRoute) => mount(ShareView, { props: { api: mockApi().api, view: view(), ai: aiView([r]) } })
    expect(show(route('openai', { enabled: true })).text()).toContain('No one')
    const local = show(route('ollama', { enabled: true, ready: true, leaves_computer: false }))
    expect(local.text()).toContain('nothing leaves it')
    expect(local.find('[data-testid="accept"]').exists()).toBe(false)
  })
})

describe('OnboardingView', () => {
  const state = (step: string, over: Record<string, unknown> = {}) => ({
    flow: { step, seen: [step], finished: false }, can_continue: true, can_back: step !== 'agent', can_skip: step === 'agent' || step === 'voice',
    skip_target: 'share', may_send: step === 'practice', can_finish: false, consent_covered: true, permissions_ok: true, ...over,
  })

  it('starts with the demo: what it will do, what it said, and the way on', async () => {
    const m = mockApi({ onboarding: vi.fn(async (a: string) => state(a === 'next' ? 'agent' : 'demo', { can_back: false, can_skip: true })),
      receiptsModel: vi.fn(async () => ({ ...emptyReceipts, available: true })) })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w.text()).toContain('See it work first')
    expect(w.text()).toContain('No AI, no key and no permission needed')
    expect(w.text()).toContain('Your files are not touched. Nothing is sent to an AI service.')
    expect(w.findAll('.demo-lines li')).toHaveLength(3)
    const go = w.get('[data-action="next"]')
    expect(go.text()).toBe('Tidy and undo')
    await go.trigger('click')
    expect(m.api.undoOpen).toHaveBeenCalledWith(true)
    const push = m.handlers.receipts as (x: unknown) => void
    push({ ...emptyReceipts, available: true, working: 'demo', said: [{ text: 'Here is a sample folder with 12 mixed files.' }], rev: 2 })
    await flushPromises()
    expect(w.get('.demo-lines').text()).toContain('12 mixed files')
    expect(w.get('[data-action="next"]').attributes('disabled')).toBeDefined()
    push({ ...emptyReceipts, available: true, said: [{ text: 'a' }, { text: 'b' }], report: { task: 't', undone: 19, stopped: false, rows: [] }, rev: 3 })
    await flushPromises()
    expect(w.text()).toContain('a receipt that says what changed')
    expect(w.get('[data-action="next"]').text()).toBe('Continue')
    await w.get('[data-action="next"]').trigger('click')
    await flushPromises()
    expect(w.find('[data-testid="page-agent"]').exists()).toBe(true)
  })

  it('a demo that fails says why and can be tried again or passed', async () => {
    const m = mockApi({ onboarding: vi.fn(async () => state('demo', { can_back: false, can_skip: true })),
      receiptsModel: vi.fn(async () => ({ ...emptyReceipts, available: true, problem: { code: 'unavailable', detail: 'x' } })) })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toContain('Nothing was changed')
    expect(w.get('[data-action="next"]').text()).toBe('Try again')
    expect(w.find('[data-action="skip"]').exists()).toBe(true)
    // A brain the app did not start: no demo, and nothing in the way.
    const other = mockApi({ onboarding: vi.fn(async () => state('demo')), receiptsModel: vi.fn(async () => emptyReceipts) })
    const w2 = mount(OnboardingView, { props: { api: other.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w2.text()).toContain('You can go on without it')
    expect(w2.get('[data-action="next"]').text()).toBe('Continue')
  })

  it('shows step n of 6 and the pages in order, calling the backend for every move', async () => {
    const onboarding = vi.fn(async (a: string) => (a === 'next' ? state('share') : state('agent')))
    const m = mockApi({ onboarding })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w.get('[data-testid="onb-step"]').text()).toContain('Step 1 of 6')
    expect(w.findAll('.pills li')).toHaveLength(7)
    await w.get('[data-action="next"]').trigger('click')
    await flushPromises()
    expect(onboarding).toHaveBeenLastCalledWith('next')
    expect(w.find('[data-testid="share"]').exists()).toBe(true)
  })

  it('the disclosure gate: Continue is off until it is accepted, and Skip is not offered', async () => {
    const m = mockApi({ onboarding: vi.fn(async () => state('share', { can_continue: false, can_skip: false })) })
    const w = mount(OnboardingView, { props: { api: m.api, view: view({}, { consent_given: false }), ai: aiView(), brain } })
    await flushPromises()
    expect(w.get('[data-action="next"]').attributes('disabled')).toBeDefined()
    expect(w.find('[data-action="skip"]').exists()).toBe(false)
    expect(w.text()).toContain('Accept what is sent to continue')
  })

  it('the agent page is the same AI list as in Settings', async () => {
    const m = mockApi()
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w.findAll('[data-ai]').map((r) => r.attributes('data-ai'))).toEqual(['openrouter', 'openai', 'ollama'])
  })

  it('the permissions page shows this OS rows with their notes', async () => {
    const m = mockApi({
      onboarding: vi.fn(async () => state('permissions')),
      permissionsCheck: vi.fn(async () => [
        { id: 'screen', state: 'info' }, { id: 'microphone', state: 'unknown' }, { id: 'elevated', state: 'info' },
      ]),
    })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w.get('[data-perm="elevated"]').text()).toContain('Esc twice may not reach Open PA')
    expect(w.get('[data-perm="microphone"]').text()).toContain('Windows Settings')
    setLang('nl')
    const nl = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(nl.get('[data-perm="elevated"]').text()).toContain('Beheerdersvensters')
  })

  it('the practice dry run is allowed only when sending is, and reports the planned steps', async () => {
    const m = mockApi({ onboarding: vi.fn(async () => state('practice')) })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    await w.get('[data-testid="practice-run"]').trigger('click')
    expect(m.api.ask).toHaveBeenCalledWith('show me a dry run', 'dry-run', null)
    ;(m.handlers.task as (t: unknown) => void)({ id: 1, text: 't', mode: 'dry-run', state: 'done', lines: ['c1 ok=true ', 'c2 ok=true ', 'say: x'], error: null })
    await flushPromises()
    expect(w.get('[data-testid="practice-result"]').text()).toBe('Planned 2 steps. Nothing was clicked.')
    const blocked = mockApi({ onboarding: vi.fn(async () => state('practice', { may_send: false })) })
    const w2 = mount(OnboardingView, { props: { api: blocked.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    expect(w2.get('[data-testid="practice-run"]').attributes('disabled')).toBeDefined()
  })

  it('says finished when the backend does', async () => {
    const m = mockApi({ onboarding: vi.fn(async (a: string) => (a === 'next' ? { ...state('done'), flow: { step: 'done', seen: [], finished: true } } : state('done'))) })
    const w = mount(OnboardingView, { props: { api: m.api, view: view(), ai: aiView(), brain } })
    await flushPromises()
    await w.get('[data-action="next"]').trigger('click')
    await flushPromises()
    expect(w.emitted('finished')).toHaveLength(1)
  })
})

describe('App shell for phases 3 and 4', () => {
  it('a first run starts with onboarding, not the popover', async () => {
    const m = mockApi({ settingsGet: vi.fn(async () => view({}, { onboarded: false })) })
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    expect(w.find('[data-testid="onboarding"]').exists()).toBe(true)
    expect(w.find('[data-testid="talk"]').exists()).toBe(false)
  })

  it('a refusal for the missing disclosure opens What is sent', async () => {
    const m = mockApi({ ask: vi.fn(async () => { throw { code: 'consent', detail: null } }), settingsGet: vi.fn(async () => view({}, { consent_given: false })) })
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    await w.get('input[type="text"]').setValue('hi')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(w.find('[data-testid="share"]').exists()).toBe(true)
  })

  it('tells the backend the mode and app for the talk key', async () => {
    const m = mockApi()
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    await w.get('[data-mode="guide"]').trigger('click')
    expect(m.api.setContext).toHaveBeenLastCalledWith('guide', null)
    w.unmount()
  })

  it('History Run again asks again in the same mode', async () => {
    const m = mockApi({ historyList: vi.fn(async () => [{ uid: 'a', text: 'open mail', mode: 'guide', app: null, state: 'done', started_ms: Date.now(), lines: [], error: null }]) })
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    await w.get('[data-nav="history"]').trigger('click')
    await flushPromises()
    await w.get('[data-uid="a"]').trigger('click')
    await w.findAll('button').find((b) => b.text() === 'Run again')!.trigger('click')
    await flushPromises()
    expect(m.api.ask).toHaveBeenCalledWith('open mail', 'guide', null)
  })
})

export type _Unused = Api

describe('Drive mode consent', () => {
  it('is locked where this version does not offer it, even with a stored consent', async () => {
    const stored = view({ drive_available: false }, { drive_consent: true })
    const m = mockApi({ settingsGet: vi.fn(async () => stored) })
    const w = mount(SettingsView, { props: { api: m.api, view: stored, ai: aiView(), brain } })
    expect(w.get('[data-testid="drive-state"]').text()).toContain('locked in this version')
    expect(w.find('[data-testid="drive-ask"]').exists()).toBe(false)
    expect(w.find('[data-testid="drive-allow"]').exists()).toBe(false)
    const app = mount(App, { props: { api: m.api } })
    await flushPromises()
    expect(app.get('[data-mode="drive"]').attributes('disabled')).toBeDefined()
  })

  it('is off by default, explains itself, needs an explicit second step and is revocable', async () => {
    const m = mockApi()
    const w = mount(SettingsView, { props: { api: m.api, view: view({ drive_available: true }), ai: aiView(), brain } })
    expect(w.get('[data-testid="drive-state"]').text()).toBe('Drive mode is off.')
    expect(w.get('[data-testid="drive"]').text()).toContain('real mouse and keyboard')
    expect(w.get('[data-testid="drive"]').text()).toContain('Esc twice')
    expect(w.get('[data-testid="drive"]').text()).toContain('lets go of any key it holds')
    await w.get('[data-testid="drive-ask"]').trigger('click')
    expect(m.api.settingsSet).not.toHaveBeenCalled()
    await w.get('[data-testid="drive-cancel"]').trigger('click')
    expect(m.api.settingsSet).not.toHaveBeenCalled()
    await w.get('[data-testid="drive-ask"]').trigger('click')
    await w.get('[data-testid="drive-allow"]').trigger('click')
    expect(m.api.settingsSet).toHaveBeenCalledWith({ drive_consent: true })
    const on = mount(SettingsView, { props: { api: m.api, view: view({ drive_available: true }, { drive_consent: true }), ai: aiView(), brain } })
    await on.get('[data-testid="drive-revoke"]').trigger('click')
    expect(m.api.settingsSet).toHaveBeenLastCalledWith({ drive_consent: false })
  })

  it('the mode switch unlocks Drive only with consent, and revoking drops back to Background', async () => {
    const m = mockApi({ settingsGet: vi.fn(async () => view({ drive_available: true }, { drive_consent: true })) })
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    expect(w.get('[data-mode="drive"]').attributes('disabled')).toBeUndefined()
    await w.get('[data-mode="drive"]').trigger('click')
    expect(m.api.setContext).toHaveBeenLastCalledWith('drive', null)
    const off = mount(App, { props: { api: mockApi().api } })
    await flushPromises()
    expect(off.get('[data-mode="drive"]').attributes('disabled')).toBeDefined()
    expect(off.get('[data-mode="drive"]').text()).toContain('Locked')
  })
})
