import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/App.vue'
import type { Api } from '../src/api'
import { lang, setLang } from '../src/i18n'
import { emptyOverlay, type BrainStatus, type TaskInfo } from '../src/types'
import { aiView, mockApi, route, view } from './fixtures'

function fakeApi(over: Partial<Api> = {}) {
  const { api, handlers } = mockApi(over as Record<string, unknown>)
  const boot = { lang: 'en' } as { lang: string }
  if ('boot' in over === false) (api.boot as ReturnType<typeof vi.fn>).mockImplementation(async () => ({
    lang: boot.lang, fake: true, backend: 'fake', modes: ['dry-run', 'background', 'guide', 'drive'], gated: ['drive'], brain: { state: 'connected' },
  }))
  return { api, emitTask: (t: TaskInfo) => handlers.task!(t as never), emitBrain: (s: BrainStatus) => handlers.brain!(s as never), boot }
}

beforeEach(() => setLang('en'))

describe('App', () => {
  it('sends a correction directly while the matching task is active', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitTask({ id: 8, text: 'draw', state: 'running', mode: 'dry-run', error: null, lines: [] })
    await w.get('input[type="text"]').setValue('use blue')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenCalledWith('use blue', 'dry-run', null, 8)
    expect(api.stopTask).not.toHaveBeenCalled()
    w.unmount()
  })

  it('has an Undo button that names the shortcut, and only one that works', async () => {
    const off = { undo_hotkey: { state: 'failed', detail: 'taken' } } as const
    for (const [v, keys] of [[view(), true], [view(off as never), false]] as const) {
      const { api } = fakeApi({ settingsGet: vi.fn(async () => v) })
      const w = mount(App, { props: { api } })
      await flushPromises()
      const b = w.get('[data-testid="undo-button"]')
      expect(b.text()).toContain('Undo')
      expect(b.text().includes('Ctrl+Alt+Shift+Backspace')).toBe(keys)
      await b.trigger('click')
      expect(api.undoShow).toHaveBeenCalledTimes(1)
      w.unmount()
    }
  })

  it.each(['cut', 'unsure'] as const)('waits with %s words in the box until Enter', async (status) => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    const task = { id: 3, text: 'send it to', state: 'running', mode: 'dry-run', error: null, lines: [] } as TaskInfo
    emitTask({ ...task, text: '' })
    emitTask({ ...task, state: 'stopped', heard: { text: 'send it to', status } })
    await flushPromises()
    const box = w.get('input[type="text"]')
    expect((box.element as HTMLInputElement).value).toBe('send it to')
    expect(w.get('[data-testid="heard-note"]').text()).toContain('nothing ran')
    expect(w.find('[data-testid="follow-up"]').exists()).toBe(false)
    expect(api.ask).not.toHaveBeenCalled()
    await box.setValue('send it to Mum')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenCalledWith('send it to Mum', 'dry-run', null, 3, true)
    expect((box.element as HTMLInputElement).value).toBe('')
    w.unmount()
  })

  it('asks about words that only sound like an undo without touching what is typed', async () => {
    const { api, handlers } = mockApi({})
    const w = mount(App, { props: { api } })
    await flushPromises()
    const heard = { text: 'undo that', status: 'unsure', heard: "I'll do that" }
    const task = { id: 6, text: 'undo that', state: 'stopped', mode: 'dry-run', error: null, lines: [], heard }
    const ask = (on: boolean) => handlers.overlay!({ ...emptyOverlay, rev: on ? 1 : 2, question: on ? { text: 'undo that', keys: null, at: null } : null } as never)
    ask(true)
    handlers.task!(task as never)
    await flushPromises()
    const box = w.get('input[type="text"]').element as HTMLInputElement
    expect(box.value).toBe('') // not even an empty box is filled
    expect(w.text()).toContain('Heard: “I\'ll do that”')
    expect(w.get('[data-testid="heard-ask"]').text()).toContain('Undo that? Nothing ran.')
    expect(api.ask).not.toHaveBeenCalled()
    await w.get('input[type="text"]').setValue('half a sen')
    await w.get('[data-testid="heard-yes"]').trigger('click')
    await flushPromises()
    expect(api.ask).toHaveBeenCalledWith('undo that', 'dry-run', null, 6, true)
    expect(box.value).toBe('half a sen')
    // The question went away: no button for an old one, but the words can be fixed.
    ask(false)
    await flushPromises()
    expect(w.find('[data-testid="heard-yes"]').exists()).toBe(false)
    await w.get('[data-testid="heard-edit"]').trigger('click')
    expect(box.value).toBe("I'll do that")
    w.unmount()
  })

  it('lists a few phrases to say when asked', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    expect(w.find('[data-testid="say-list"]').exists()).toBe(false)
    await w.get('[data-testid="say"]').trigger('click')
    expect(w.get('[data-testid="say-list"]').text()).toContain('“Scroll down”')
    expect(w.get('[data-testid="say"]').attributes('aria-expanded')).toBe('true')
    await w.get('[data-testid="say"]').trigger('click')
    expect(w.find('[data-testid="say-list"]').exists()).toBe(false)
    w.unmount()
  })

  it('shows the heard words and puts the command they were meant to be in the box', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitTask({ id: 3, text: '', state: 'stopped', mode: 'dry-run', error: null, lines: [], heard: { text: 'type hello world', status: 'unsure', heard: 'Tight hello world' } } as TaskInfo)
    await flushPromises()
    expect(w.text()).toContain('Heard: “Tight hello world”')
    expect((w.get('input[type="text"]').element as HTMLInputElement).value).toBe('type hello world')
    expect(api.ask).not.toHaveBeenCalled()
    w.unmount()
  })

  it('shows what was heard and lets the user fix it while it runs', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitTask({ id: 4, text: 'open male', state: 'running', mode: 'dry-run', error: null, lines: [], heard: { text: 'open male', status: 'run' } })
    await flushPromises()
    expect(w.text()).toContain('Heard: “open male”')
    expect((w.get('input[type="text"]').element as HTMLInputElement).value).toBe('')
    await w.get('[data-testid="heard-edit"]').trigger('click')
    expect(api.stopTask).not.toHaveBeenCalled()
    await w.get('input[type="text"]').setValue('open mail')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenLastCalledWith('open mail', 'dry-run', null, 4, true)
    // An emptied box is a new request, and typed text is never replaced.
    await w.get('input[type="text"]').setValue('my own words')
    emitTask({ id: 5, text: 'I will do that', state: 'stopped', mode: 'dry-run', error: null, lines: [], heard: { text: 'I will do that', status: 'unsure' } })
    await flushPromises()
    expect((w.get('input[type="text"]').element as HTMLInputElement).value).toBe('my own words')
    w.unmount()
  })

  it('keeps the live microphone visible across turns and locks sharing controls', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="live-voice"]').trigger('click')
    await flushPromises()
    expect(api.pttPress).toHaveBeenCalledWith(undefined, true)
    emitTask({ id: 1, text: 'draw', state: 'done', mode: 'dry-run', error: null, lines: [] })
    await flushPromises()
    expect(w.get('[data-testid="live-status"]').text()).toContain('60 seconds')
    expect(w.find('[data-mode="guide"]').exists()).toBe(false)
    expect(w.get('[data-nav="settings"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(api.pttRelease).toHaveBeenCalledOnce()
    expect(w.find('[data-testid="wave"]').exists()).toBe(false)
    w.unmount()
  })

  it('does not open the microphone if dismissed while waiting for scope', async () => {
    let ready!: () => void
    const wait = new Promise<void>((resolve) => { ready = resolve })
    const { api } = fakeApi({ setContext: vi.fn(() => wait) })
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="live-voice"]').trigger('click')
    await w.get('main').trigger('keydown.esc')
    ready()
    await flushPromises()
    expect(api.pttPress).not.toHaveBeenCalled()
    w.unmount()
  })

  it('asks with the chosen mode', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-mode="guide"]').trigger('click')
    await w.get('input[type="text"]').setValue('open settings')
    await w.get('form').trigger('submit')
    expect(api.ask).toHaveBeenCalledWith('open settings', 'guide', null)
  })

  it('a task paused by the lock waits for Continue', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    const task = { id: 7, text: 'run', mode: 'background', state: 'running', lines: [], error: null } as unknown as TaskInfo
    emitTask({ ...task, paused: true })
    await flushPromises()
    expect(w.get('[data-testid="paused"]').text()).toContain('the screen was locked')
    expect(w.find('[data-testid="stop-task"]').exists()).toBe(true)
    await w.get('[data-testid="continue-task"]').trigger('click')
    expect(api.continueTask).toHaveBeenCalledWith(7)
    emitTask({ ...task, paused: false })
    await flushPromises()
    expect(w.find('[data-testid="paused"]').exists()).toBe(false)
  })

  it('shows task updates from the backend and Stop calls stop_task', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitTask({ id: 7, text: 'run', mode: 'dry-run', state: 'running', lines: ['session s1 with openpa/0.2'], error: null })
    await flushPromises()
    expect(w.text()).toContain('session s1')
    await w.get('[data-testid="stop-task"]').trigger('click')
    expect(api.stopTask).toHaveBeenCalledWith(7)
    emitTask({ id: 7, text: 'run', mode: 'dry-run', state: 'stopped', lines: [], error: null })
    await flushPromises()
    expect(w.text()).toContain('Stopped')
    expect(w.find('[data-testid="stop-task"]').exists()).toBe(false)
  })

  it('translates a refusal from Rust by its code', async () => {
    const { api } = fakeApi({ ask: vi.fn(async () => { throw { code: 'busy', detail: null } }) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[type="text"]').setValue('x')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toContain('A task is already running')
  })

  it('follows the backend language, Dutch included', async () => {
    const { api, boot } = fakeApi()
    boot.lang = 'nl'
    const w = mount(App, { props: { api } })
    await flushPromises()
    expect(lang.value).toBe('nl')
    expect(w.text()).toContain('Geschiedenis')
    expect(w.get('input[type="text"]').attributes('placeholder')).toContain('Vraag Open PA')
  })

  it('shows the brain line and retries a failed connection', async () => {
    const { api, emitBrain } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitBrain({ state: 'disconnected', detail: 'nothing answers' })
    await flushPromises()
    expect(w.text()).toContain('Brain not reachable')
    const retry = w.findAll('button').find((b) => b.text() === 'Check again')!
    await retry.trigger('click')
    await flushPromises()
    expect(api.brainStatus).toHaveBeenCalledWith(true)
    // The bar shows the brain line only while something is wrong.
    expect(w.text()).not.toContain('Brain not reachable')
  })

  it('no AI ready: the home page asks for the yes, by the exact name', async () => {
    const waiting = aiView([route('openai', { enabled: true, receiver: 'OpenAI, in the US' })], { saved: ['openai'] })
    const { api } = fakeApi({ aiView: vi.fn(async () => waiting) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    expect(w.get('[data-testid="ai-chip"]').text()).toContain('No AI is ready')
    expect(w.get('[data-testid="ai-next"]').text()).toContain('go to: OpenAI, in the US.')
    await w.get('[data-testid="ai-next"] [data-action="allow"]').trigger('click')
    expect(api.aiAllow).toHaveBeenCalledWith('openai', 'OpenAI, in the US')
  })

  it('the AI chip names the AI in use, opens the list, and follows changes', async () => {
    const m = mockApi()
    const w = mount(App, { props: { api: m.api } })
    await flushPromises()
    expect(w.get('[data-testid="ai-chip"]').text()).toContain('OpenRouter')
    expect(w.find('[data-testid="ai-next"]').exists()).toBe(false)
    m.handlers.ai!(aiView([route('ollama', { enabled: true, ready: true, leaves_computer: false })]) as never)
    await flushPromises()
    expect(w.get('[data-testid="ai-chip"]').text()).toContain('Ollama, on this computer')
    await w.get('[data-testid="ai-chip"]').trigger('click')
    expect(w.find('[data-testid="ai-models"]').exists()).toBe(true)
  })

  it('Private mode: picks one app and sends it with the request', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[value="app"]').setValue(true)
    await flushPromises()
    expect(api.listApps).toHaveBeenCalled()
    await w.get('select').setValue('gedit')
    await w.get('input[type="text"]').setValue('type hello')
    await w.get('form').trigger('submit')
    expect(api.ask).toHaveBeenCalledWith('type hello', 'dry-run', 'gedit')
  })

  it('blocks empty private scope for both input paths and keeps a rejected draft', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[value="app"]').setValue(true)
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(api.pttPress).not.toHaveBeenCalled()
    const input = w.get('input[type="text"]')
    await input.setValue('confidential')
    await w.get('form').trigger('submit')
    expect(api.ask).not.toHaveBeenCalled()
    expect((input.element as HTMLInputElement).value).toBe('confidential')
    expect(w.get('[role="alert"]').text()).toContain('Choose an app')
  })

  it('redirects a running task and sends the selected context with the next request only', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    const task: TaskInfo = { id: 5, text: 'draw a line', state: 'running', mode: 'dry-run', error: null, lines: [] }
    emitTask(task)
    await flushPromises()
    await w.get('[data-testid="follow-up"]').trigger('click')
    expect(api.stopTask).toHaveBeenCalledWith(5)
    emitTask({ ...task, state: 'stopped' })
    await w.get('input[type="text"]').setValue('make it blue')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenCalledWith('make it blue', 'dry-run', null, 5)
    await w.get('input[type="text"]').setValue('another task')
    await w.get('form').trigger('submit')
    expect(api.ask).toHaveBeenLastCalledWith('another task', 'dry-run', null)
  })

  it('switches to voice with context, and Escape cancels instead of sending speech', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    emitTask({ id: 6, text: 'help', state: 'done', mode: 'dry-run', error: null, lines: [] })
    await flushPromises()
    await w.get('[data-testid="follow-up"]').trigger('click')
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(api.pttPress).toHaveBeenCalledWith(6)
    await w.get('main').trigger('keydown.esc')
    expect(api.pttRelease).not.toHaveBeenCalled()
    expect(api.hidePopover).toHaveBeenCalled()
    w.unmount()
  })

  it('restores private scope for a history replay', async () => {
    const entry = { uid: 'one', text: 'inspect', mode: 'guide', app: 'gedit', state: 'done', started_ms: Date.now(), lines: [], error: null }
    const { api } = fakeApi({ historyList: vi.fn(async () => [entry]) })
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-nav="history"]').trigger('click')
    await flushPromises()
    await w.get('[data-uid="one"]').trigger('click')
    await w.get('[data-testid="history-detail"] button').trigger('click')
    await flushPromises()
    expect(api.ask).toHaveBeenCalledWith('inspect', 'guide', 'gedit')
    expect((w.get('select').element as HTMLSelectElement).value).toBe('gedit')
    w.unmount()
  })

  it('leaves recording mode at the microphone time limit even if the task is running', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { api } = fakeApi({ micLevel: vi.fn(async () => null) })
    const w = mount(App, { props: { api } })
    try {
      await flushPromises()
      await w.get('[data-testid="mic"]').trigger('click')
      await flushPromises()
      await vi.advanceTimersByTimeAsync(60)
      expect(w.find('[data-testid="wave"]').exists()).toBe(false)
      expect(api.pttRelease).not.toHaveBeenCalled()
    } finally {
      w.unmount()
      vi.useRealTimers()
    }
  })

  it('Whole screen sends no app', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[type="text"]').setValue('hi')
    await w.get('form').trigger('submit')
    expect(api.ask).toHaveBeenCalledWith('hi', 'dry-run', null)
  })

  it('Background mode needs an app first and says so, without asking the backend', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-mode="background"]').trigger('click')
    await w.get('input[type="text"]').setValue('hi')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).not.toHaveBeenCalled()
    expect(w.get('[role="alert"]').text()).toContain('Background mode needs one app')
  })

  it('shows the reason when the app list is not available', async () => {
    const { api } = fakeApi({ listApps: vi.fn(async () => { throw { code: 'backend', detail: 'not on Windows' } }) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[value="app"]').setValue(true)
    await flushPromises()
    expect(w.text()).toContain('not on Windows')
  })

  it('shows a live waveform while the mic is open, and says when the mic is silent', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    const { api } = fakeApi({ micLevel: vi.fn(async () => 0) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(api.pttPress).toHaveBeenCalled()
    expect(w.find('[data-testid="wave"]').exists()).toBe(true)
    await vi.advanceTimersByTimeAsync(1700)
    expect(api.micLevel).toHaveBeenCalled()
    expect(w.find('[data-testid="silent"]').exists()).toBe(true)
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(api.pttRelease).toHaveBeenCalled()
    expect(w.find('[data-testid="wave"]').exists()).toBe(false)
    vi.useRealTimers()
  })

  it('the Voice chip shows the speech-to-text model and picks a microphone', async () => {
    const { api } = fakeApi({ settingsGet: vi.fn(async () => view({}, { stt: 'whisper-local' })) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    expect(w.get('[data-testid="voice-chip"]').text()).toContain('Whisper (this PC)')
    await w.get('[data-testid="voice-chip"]').trigger('click')
    await flushPromises()
    expect(w.find('[data-stt="whisper:small"]').exists()).toBe(true)
    await w.get('[data-mic="Headset Mic"]').trigger('click')
    expect(api.settingsSet).toHaveBeenCalledWith({ mic_device: 'Headset Mic' })
  })

  it('leaves recording mode when the backend ends the voice task', async () => {
    const { api, emitTask } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    expect(w.find('[data-testid="wave"]').exists()).toBe(true)
    emitTask({ id: 3, text: '', mode: 'dry-run', state: 'failed', lines: [], error: 'No speech heard' })
    await flushPromises()
    expect(w.find('[data-testid="wave"]').exists()).toBe(false)
  })

  it('does not call the mic silent after it heard you and you stopped talking', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout', 'Date'] })
    let loud = true
    const { api } = fakeApi({ micLevel: vi.fn(async () => (loud ? 0.6 : 0)) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-testid="mic"]').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(400)
    loud = false
    await vi.advanceTimersByTimeAsync(3000)
    expect(w.find('[data-testid="wave"]').exists()).toBe(true)
    expect(w.find('[data-testid="silent"]').exists()).toBe(false)
    vi.useRealTimers()
  })

  it('hides the bar after a Drive request so the user\'s app is in front again', async () => {
    const { api } = fakeApi({ settingsGet: vi.fn(async () => view({ drive_available: true }, { drive_consent: true })) } as Partial<Api>)
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('[data-mode="drive"]').trigger('click')
    await w.get('input[type="text"]').setValue('play the game')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenCalled()
    expect(api.hidePopover).toHaveBeenCalled()
  })

  it('keeps the bar open after a Dry run request', async () => {
    const { api } = fakeApi()
    const w = mount(App, { props: { api } })
    await flushPromises()
    await w.get('input[type="text"]').setValue('hi')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(api.ask).toHaveBeenCalled()
    expect(api.hidePopover).not.toHaveBeenCalled()
  })
})
