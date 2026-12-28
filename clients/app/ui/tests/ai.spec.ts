import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { activeLine, amount, moved, next, receivers, rowLine, usageLine, voiceStays } from '../src/ai'
import AiModels from '../src/components/AiModels.vue'
import { setLang } from '../src/i18n'
import type { AiRoute, AiView, BrainStatus } from '../src/types'
import { aiView, mockApi, route } from './fixtures'

beforeEach(() => setLang('en'))
const started: BrainStatus = { state: 'started' }

function open(ai: AiView, over: Record<string, unknown> = {}, brain = started) {
  const m = mockApi(over)
  return { api: m.api, w: mount(AiModels, { props: { api: m.api, ai, brain } }) }
}
/** One AI, opened. */
async function detail(r: AiRoute, more: Partial<AiView> = {}, over: Record<string, unknown> = {}) {
  const x = open(aiView([r], { saved: [], ...more }), over)
  await x.w.get('.ai-name').trigger('click')
  return x
}

describe('what the list says', () => {
  it('receivers are the ones that are on and allowed and leave this computer', () => {
    const v = aiView([
      route('openai', { enabled: true, accepted: true }), route('gemini', { enabled: true }), route('deepseek', { accepted: true }),
      route('ollama', { enabled: true, accepted: true, leaves_computer: false }),
    ])
    expect(receivers(v.list)).toEqual(['openai Inc'])
  })

  it('asks for one thing at a time: a key, then the yes, then what the brain says', () => {
    const at = (over: Partial<AiRoute>, saved: string[] = []) => next(aiView([route('openai', { enabled: true, ...over })], { saved }))
    expect(at({})).toEqual({ do: 'fix', id: 'openai', why: 'Needs a key.' })
    expect(at({}, ['openai'])).toEqual({ do: 'allow', id: 'openai', receiver: 'openai Inc' })
    expect(at({ accepted: true, has_key: true, status: 'needs a spending limit' }, ['openai'])).toEqual({ do: 'fix', id: 'openai', why: 'needs a spending limit' })
    expect(at({ ready: true })).toBeNull()
    expect(next(aiView([route('openrouter', { enabled: true })], { saved: [] }))).toEqual({ do: 'setup' })
    expect(next(aiView([route('openai')]))).toEqual({ do: 'setup' })
    // Not our brain, or a scripted run: nothing to ask here.
    expect(next(aiView([route('openai')], { own: false }))).toBeNull()
  })

  it('names the AI in use, and says so when there is none', () => {
    expect(activeLine(aiView(), false)).toBe('OpenRouter')
    expect(activeLine(aiView([route('openai')]), false)).toBe('No AI is ready')
    expect(activeLine(aiView([], { list: null }), false)).toBe('AI not set up yet')
    expect(activeLine(aiView(), true)).toBe('Chosen by the other brain')
  })

  it('says the voice stays here only when that is known', () => {
    const used = aiView()
    used.list!.voice = [{ id: 'speech:openai', job: 'speech', receiver: 'OpenAI', accepted: true, in_use: true, key_env: null, requests_today: 0 }]
    expect(voiceStays(false, aiView())).toBe(true)
    expect(voiceStays(false, used)).toBe(false)
    expect(voiceStays(false, aiView(undefined, { own: false }))).toBe(false)
    expect(voiceStays(true, used)).toBe(true)
  })

  it('counts what is left today', () => {
    expect(usageLine(route('openrouter', { requests_per_day: 50, requests_today: 60 }))).toBe('0 of 50 requests left today')
    expect(usageLine(route('openai', { usd_per_day: 2, usd_today: 0.004 }))).toBe('$0.0040 of $2.00 used today')
    expect(rowLine(route('openai', { enabled: true, needs_key: false }), false)).toBe('Waiting for you to allow it')
    expect(rowLine(route('openai', { enabled: true, accepted: true }), true)).toBe('Getting ready')
  })

  it('moves one row and sends the whole order', () => {
    const l = aiView().list!
    expect(moved(l, 'ollama', -1)).toEqual(['openrouter', 'ollama', 'openai'])
    expect(moved(l, 'openrouter', -1)).toBeNull()
  })

  it('reads only plain dollar amounts', () => {
    expect(['2', '2.50', '2,50', '$ 3'].map(amount)).toEqual([2, 2.5, 2.5, 3])
    expect(['', 'two', '-1', '1e3', '99999', '1.2.3', 'NaN'].map(amount)).toEqual(Array(7).fill(null))
  })
})

describe('AiModels', () => {
  it('turns an AI on, moves it, and moves it with the keyboard', async () => {
    const { api, w } = open(aiView())
    expect(api.aiView).toHaveBeenCalled()
    await w.get('[data-ai="openai"] input[role="switch"]').setValue(true)
    expect(api.aiSet).toHaveBeenLastCalledWith({ id: 'openai', enabled: true })
    await w.get('[data-ai="ollama"] [data-action="up"]').trigger('click')
    expect(api.aiSet).toHaveBeenLastCalledWith({ order: ['openrouter', 'ollama', 'openai'] })
    await w.get('[data-ai="openrouter"] .ai-name').trigger('keydown', { key: 'ArrowDown', altKey: true })
    expect(api.aiSet).toHaveBeenLastCalledWith({ order: ['openai', 'openrouter', 'ollama'] })
  })

  it('the yes carries the name exactly as it is shown, and can be taken back', async () => {
    const name = 'OpenAI, through  a gateway (US)'
    const { api, w } = await detail(route('openai', { receiver: name }))
    expect(w.get('[data-testid="receiver"]').element.textContent).toBe(name)
    await w.get('[data-action="allow"]').trigger('click')
    expect(api.aiAllow).toHaveBeenCalledWith('openai', name)
    const yes = await detail(route('openai', { accepted: true }))
    await yes.w.get('[data-action="withdraw"]').trigger('click')
    expect(yes.api.aiWithdraw).toHaveBeenCalledWith('openai')
  })

  it('checks a key before saving it, and clears it from the page', async () => {
    const { api, w } = await detail(route('openai'))
    const box = w.get('input[type="password"]')
    await box.setValue('<TEST_KEY>')
    await w.get('.ai-key [data-action="save"]').trigger('click')
    await flushPromises()
    expect(api.aiKeySave).toHaveBeenCalledWith('openai', '<TEST_KEY>', false)
    expect((box.element as HTMLInputElement).value).toBe('')
    expect(w.html()).not.toContain('<TEST_KEY>')
  })

  it('does not save a refused key unless the user asks for it', async () => {
    const aiKeySave = vi.fn(async () => ({ saved: false, status: 'invalid', message: 'OpenAI refused this key.' }))
    const { w } = await detail(route('openai'), {}, { aiKeySave })
    expect(w.find('[data-action="unchecked"]').exists()).toBe(false)
    await w.get('input[type="password"]').setValue('<TEST_KEY>')
    await w.get('.ai-key [data-action="save"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="key-answer"]').text()).toBe('OpenAI refused this key.')
    await w.get('[data-action="unchecked"]').trigger('click')
    expect(aiKeySave).toHaveBeenLastCalledWith('openai', '<TEST_KEY>', true)
  })

  it('a saved key is never shown, only replaced or removed', async () => {
    const { api, w } = await detail(route('openai'), { saved: ['openai'] })
    expect(w.find('input[type="password"]').exists()).toBe(false)
    expect(w.text()).toContain('Key saved in Windows Credential Manager')
    await w.get('[data-action="remove"]').trigger('click')
    expect(api.aiKeyRemove).toHaveBeenCalledWith('openai')
  })

  it('a paid AI asks for a limit first, and for prices it does not know', async () => {
    const { api, w } = await detail(route('openai', { price_from: null }))
    expect(w.get('[data-testid="limit-first"]').text()).toContain('stays off')
    const limit = w.get('#openai-limit')
    await limit.setValue('lots')
    expect(w.text()).toContain('Type an amount in dollars')
    await limit.trigger('keydown', { key: 'Enter' })
    expect(api.aiSet).not.toHaveBeenCalled()
    await limit.setValue('2,50')
    await limit.trigger('keydown', { key: 'Enter' })
    expect(api.aiSet).toHaveBeenLastCalledWith({ id: 'openai', usd_per_day: 2.5 })
    await w.get('#openai-in').setValue('1')
    await w.get('#openai-in').trigger('keydown', { key: 'Enter' })
    expect(api.aiSet).toHaveBeenLastCalledWith({ id: 'openai', usd_in: 1 })
  })

  it('asks ChatGPT only on a press, and only after the yes', async () => {
    const first = await detail(route('codex', { accepted: false }))
    expect(vi.mocked(first.api.aiCheck).mock.calls).toEqual([['codex']]) // the sign-in only
    expect(first.w.find('[data-action="try"]').exists()).toBe(false)
    const { api, w } = await detail(route('codex', { accepted: true }))
    expect(vi.mocked(api.aiCheck).mock.calls).toEqual([['codex']])
    await w.get('[data-action="try"]').trigger('click')
    expect(api.aiCheck).toHaveBeenLastCalledWith('codex', true)
  })

  it('the free Gemini plan warns and needs the region', async () => {
    const { api, w } = await detail(route('gemini', { kind: 'free' }))
    expect(w.text()).toContain('people at Google may read what you send')
    await w.get('input[type="checkbox"]:not([role])').setValue(true)
    expect(api.aiSet).toHaveBeenLastCalledWith({ id: 'gemini', region_ok: true })
    await w.get('input[value="paid"]').setValue(true)
    expect(api.aiSet).toHaveBeenLastCalledWith({ id: 'gemini', tier: 'paid' })
  })

  it('downloads an Ollama model only after its size was agreed to', async () => {
    const checked = { ollama: { id: 'ollama', status: 'ok', message: 'Ollama is running.', suggested: { name: 'qwen', size_gb: 3.3, installed: false },
      models: [{ name: 'big', size_gb: 40, vision: false, fits: false }] } }
    const { api, w } = await detail(route('ollama', { kind: 'local', leaves_computer: false, needs_key: false }), { checked })
    expect(api.aiCheck).not.toHaveBeenCalled()
    expect(w.text()).toContain("40 GB, too big for this computer's memory, can't see pictures")
    // Said before it is picked, and it can't be picked.
    expect(w.text()).toContain("a model that can't see pictures can't be used. Pick one that can, such as qwen3-vl.")
    expect((w.get('input[name="ollama-model"]').element as HTMLInputElement).disabled).toBe(true)
    await w.get('[data-action="offer"]').trigger('click')
    expect(api.aiDownload).not.toHaveBeenCalled()
    await w.get('[data-action="download"]').trigger('click')
    expect(api.aiDownload).toHaveBeenCalledWith('qwen', 3.3)
    await w.setProps({ ai: aiView([route('ollama')], { checked, download: { model: 'qwen', state: 'downloading', doing: '', share: 0.42 } }) })
    expect(w.text()).toContain('42%')
    await w.get('[data-action="cancel"]').trigger('click')
    expect(api.aiDownloadCancel).toHaveBeenCalled()
  })

  it('shows a refusal, and changes nothing in a brain it did not start', async () => {
    expect(open(aiView([], { problem: 'Who receives your data has changed.' })).w.get('[role="alert"]').text()).toContain('has changed')
    const { w } = open(aiView(undefined, { own: false }), {}, { state: 'connected' })
    expect(w.text()).toContain('its own AI list')
    expect(w.find('[data-ai]').exists()).toBe(false)
  })

  it('is Dutch for a Dutch UI', async () => {
    setLang('nl')
    const { w } = await detail(route('openai', { usd_per_day: 2.5, usd_today: 1 }))
    expect(w.text()).toContain('Toestaan')
    expect((w.get('#openai-limit').element as HTMLInputElement).value).toBe('2,50')
  })
})
