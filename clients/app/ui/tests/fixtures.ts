import { vi } from 'vitest'
import type { Api } from '../src/api'
import { emptyReceipts, type AiRoute, type AiView, type Settings, type SettingsView } from '../src/types'

export const settings = (over: Partial<Settings> = {}): Settings => ({
  never_touch: [], tell_new_version: false, version_seen: '',
  language: '', onboarded: true, onboarding_step: 'agent', default_mode: 'dry-run',
  talk_shortcut: 'ctrl+space', undo_shortcut: 'ctrl+alt+shift+backspace', voice_on: false, voice_rate: 0.5, stt: '', stt_language: '', stt_words: '', auto_start_brain: true,
  launch_at_login: false, away_notices: false, consent_given: true, private_app: '', drive_consent: false, mic_device: '', ...over,
})

export const route = (id: string, over: Partial<AiRoute> = {}): AiRoute => ({
  id, receiver: `${id} Inc`, kind: 'paid', enabled: false, ready: false, status: 'off', accepted: false, leaves_computer: true,
  model: 'm', vision: true, needs_key: true, has_key: false, requests_today: 0, requests_per_day: null, usd_today: 0, usd_per_day: null,
  usd_in: null, usd_out: null, price_from: 'list', base_url: null, tier: null, region_ok: false, warning: '', ...over,
})

/** OpenRouter ready, OpenAI off, Ollama off. */
export const aiView = (routes = [
  route('openrouter', { kind: 'free', enabled: true, accepted: true, ready: true, has_key: true, requests_today: 12, requests_per_day: 50, receiver: 'OpenRouter, and the company that runs the model' }),
  route('openai', { usd_in: 1, usd_out: 2 }),
  route('ollama', { kind: 'local', leaves_computer: false, needs_key: false, receiver: 'Ollama' }),
], over: Partial<AiView> = {}): AiView => ({
  own: true, list: { active: true, routes, voice: [], usual_requests: 6, spending_unknown: false }, checked: {}, checking: [], download: null,
  problem: null, saved: ['openrouter'],
  known: [
    { id: 'openrouter', key: 'OPENROUTER_API_KEY', key_page: 'https://openrouter.ai/settings/keys' },
    { id: 'openai', key: 'OPENAI_API_KEY', key_page: 'https://platform.openai.com/api-keys' },
    { id: 'codex', key: null, key_page: null }, { id: 'ollama', key: null, key_page: null },
    { id: 'gemini', key: 'GEMINI_API_KEY', key_page: null }, { id: 'custom', key: 'OPENAI_COMPATIBLE_API_KEY', key_page: null },
  ], ...over,
})

export const view = (over: Partial<SettingsView> = {}, s: Partial<Settings> = {}): SettingsView => ({
  settings: settings(s), hotkey: { state: 'global' }, talk_display: 'Ctrl+Space', undo_hotkey: { state: 'global' }, undo_display: 'Ctrl+Alt+Shift+Backspace', default_undo: 'ctrl+alt+shift+backspace', drive_available: false,
  default_talk: 'ctrl+space', voice_local: false, speech_models: ['parakeet:v3', 'whisper:small'], speech_models_mb: [670, 250],
  stt_languages: ['', 'en', 'nl'], mic: 'fake', recording: false, never_touch_unread: false, ...over,
})

/** Every call the UI can make, as a mock; override what a test cares about. */
export function mockApi(over: Record<string, unknown> = {}) {
  const handlers: Record<string, (p: never) => void> = {}
  const api = {
    boot: vi.fn(async () => ({ lang: 'en', fake: true, backend: 'fake', modes: ['dry-run', 'background', 'guide', 'drive'], gated: ['drive'], brain: { state: 'connected' } })),
    ask: vi.fn(async () => 1),
    stopTask: vi.fn(async () => true),
    continueTask: vi.fn(async () => true),
    listTasks: vi.fn(async () => []),
    brainStatus: vi.fn(async () => ({ state: 'started' })),
    aiView: vi.fn(async () => aiView()),
    aiSet: vi.fn(async () => {}),
    aiAllow: vi.fn(async () => {}),
    aiWithdraw: vi.fn(async () => {}),
    aiCheck: vi.fn(async () => {}),
    aiDownload: vi.fn(async () => {}),
    aiDownloadCancel: vi.fn(async () => {}),
    aiKeySave: vi.fn(async () => ({ saved: true, status: 'ok', message: 'The key works.' })),
    aiKeyRemove: vi.fn(async () => {}),
    onAi: vi.fn(async (f: (p: never) => void) => { handlers.ai = f; return () => {} }),
    listApps: vi.fn(async () => [{ name: 'firefox', pid: 11 }, { name: 'gedit', pid: 12 }]),
    confirmAnswer: vi.fn(async () => {}),
    overlayModel: vi.fn(async () => ({ state: 'idle', say: null, drawings: [], confirm: null, error: null, rev: 0 })),
    settingsGet: vi.fn(async () => view()),
    settingsSet: vi.fn(async (patch: Record<string, unknown>) => view({}, patch as Partial<Settings>)),
    acceptConsent: vi.fn(async () => view()),
    fitPopover: vi.fn(async () => {}),
    hidePopover: vi.fn(async () => {}),
    newVersion: vi.fn(async () => null),
    listMics: vi.fn(async () => ['Microphone Array', 'Headset Mic']),
    micLevel: vi.fn(async () => 0.4),
    onLanguage: vi.fn(async (f: (p: never) => void) => { handlers.language = f; return () => {} }),
    onSummon: vi.fn(async () => () => {}),
    setContext: vi.fn(async () => {}),
    pttPress: vi.fn(async () => {}),
    pttRelease: vi.fn(async () => {}),
    speechStatus: vi.fn(async () => ({ runtime: { state: 'ready' }, models: [['parakeet:v3', false], ['whisper:small', true]] })),
    speechInstall: vi.fn(async () => {}),
    speechCancel: vi.fn(async () => {}),
    speechRemove: vi.fn(async () => {}),
    historyList: vi.fn(async () => []),
    historyClear: vi.fn(async () => {}),
    undoShow: vi.fn(async () => {}),
    undoOpen: vi.fn(async () => {}),
    receiptsModel: vi.fn(async () => emptyReceipts),
    onReceipts: vi.fn(async (f: (p: never) => void) => { handlers.receipts = f; return () => {} }),
    notes: vi.fn(async () => ({ ok: true, error: null, app: null, apps: {}, enabled: true })),
    permissionsCheck: vi.fn(async () => []),
    onboarding: vi.fn(async () => ({ flow: { step: 'agent', seen: ['agent'], finished: false }, can_continue: true, can_back: false, can_skip: true, skip_target: 'share', may_send: false, can_finish: false, consent_covered: true, permissions_ok: true })),
    onTask: vi.fn(async (f: (p: never) => void) => { handlers.task = f; return () => {} }),
    onBrain: vi.fn(async (f: (p: never) => void) => { handlers.brain = f; return () => {} }),
    onOverlay: vi.fn(async (f: (p: never) => void) => { handlers.overlay = f; return () => {} }),
    onSpeech: vi.fn(async (f: (p: never) => void) => { handlers.speech = f; return () => {} }),
    ...over,
  } as unknown as Api
  return { api, handlers }
}
