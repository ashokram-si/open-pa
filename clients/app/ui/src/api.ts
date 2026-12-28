// The only place the webview talks to Rust. The capability file allows
// exactly these commands and the two event listeners; nothing else.
import { invoke } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'
import type {
  AiView, AppEntry, AppError, Boot, BrainStatus, HistoryEntry, KeyAnswer, Lang, NewVersion, NotesAnswer, OnboardingView, OverlayModel,
  PermissionRow, ReceiptAction, ReceiptsModel, SettingsView, SpeechProgress, SpeechStatus, TaskInfo,
} from './types'
import type { Overview } from './overview/types'

export const api = {
  boot: (locale: string) => invoke<Boot>('boot', { locale }),
  /** `corrects`: `previous` is a push to talk whose words the user fixed or confirmed. */
  ask: (text: string, mode: string, appName?: string | null, previous?: number, corrects = false) =>
    invoke<number>('ask', { text, mode, appName: appName ?? null, previous, corrects }),
  listApps: () => invoke<AppEntry[]>('list_apps'),
  /** `key`: answered from the keyboard (or a screen reader), not with a click. */
  confirmAnswer: (confirmId: string, approved: boolean, key: boolean) => invoke<void>('confirm_answer', { confirmId, approved, key }),
  receiptsModel: () => invoke<ReceiptsModel>('receipts_model'),
  receiptAction: (action: ReceiptAction) => invoke<void>('receipt_action', { action }),
  /** Saves the shown receipt in Downloads; the file's name. */
  receiptSave: () => invoke<string>('receipt_save'),
  onReceipts: (f: (m: ReceiptsModel) => void): Promise<UnlistenFn> => listen<ReceiptsModel>('receipts-model', (e) => f(e.payload)),
  /** The last 30 days, counted by the brain from the undo history. */
  overview: () => invoke<Overview>('overview'),
  overviewOpen: () => invoke<void>('overview_open'),
  undoShow: () => invoke<void>('undo_show'),
  undoOpen: (demo: boolean) => invoke<void>('undo_open', { demo }),
  fitCard: (height: number) => invoke<void>('fit_card', { height }),
  overlayModel: () => invoke<OverlayModel>('overlay_model'),
  stopTask: (id: number) => invoke<boolean>('stop_task', { id }),
  continueTask: (id: number) => invoke<boolean>('continue_task', { id }),
  listTasks: () => invoke<TaskInfo[]>('list_tasks'),
  brainStatus: (retry: boolean) => invoke<BrainStatus>('brain_status', { retry }),
  /** The user's AI list; asking also fetches today's counts, which come with `onAi`. */
  aiView: () => invoke<AiView>('ai_view'),
  aiSet: (settings: Record<string, unknown>) => invoke<void>('ai_set', { settings }),
  /** `receiver`: exactly the words the user saw. */
  aiAllow: (id: string, receiver: string) => invoke<void>('ai_allow', { id, receiver }),
  aiWithdraw: (id: string) => invoke<void>('ai_withdraw', { id }),
  aiCheck: (id: string, ask = false) => invoke<void>('ai_check', { id, ask }),
  aiDownload: (model: string, gb: number) => invoke<void>('ai_download', { model, gb }),
  aiDownloadCancel: () => invoke<void>('ai_download_cancel'),
  aiKeySave: (id: string, value: string, unchecked: boolean) => invoke<KeyAnswer>('ai_key_save', { id, value, unchecked }),
  aiKeyRemove: (id: string) => invoke<void>('ai_key_remove', { id }),
  onAi: (f: (v: AiView) => void): Promise<UnlistenFn> => listen<AiView>('ai-changed', (e) => f(e.payload)),
  onTask: (f: (t: TaskInfo) => void): Promise<UnlistenFn> => listen<TaskInfo>('task-changed', (e) => f(e.payload)),
  settingsGet: () => invoke<SettingsView>('settings_get'),
  settingsSet: (patch: Record<string, unknown>) => invoke<SettingsView>('settings_set', { patch }),
  acceptConsent: () => invoke<SettingsView>('accept_consent'),
  setContext: (mode: string, appName: string | null) => invoke<void>('set_context', { mode, appName }),
  pttPress: (previous?: number, live = false) => invoke<void>('ptt_press', { previous, live }),
  pttRelease: () => invoke<void>('ptt_release'),
  speechStatus: () => invoke<SpeechStatus>('speech_status'),
  speechInstall: (model: string) => invoke<void>('speech_install', { model }),
  speechCancel: () => invoke<void>('speech_cancel'),
  speechRemove: (model: string) => invoke<void>('speech_remove', { model }),
  historyList: () => invoke<HistoryEntry[]>('history_list'),
  historyClear: () => invoke<void>('history_clear'),
  notes: (action: 'list' | 'add' | 'remove', appName?: string, note?: string) =>
    invoke<NotesAnswer>('notes', { action, appName: appName ?? null, note: note ?? null }),
  /** Null unless the user asked to be told and there is one. */
  newVersion: () => invoke<NewVersion | null>('new_version'),
  permissionsCheck: () => invoke<PermissionRow[]>('permissions_check'),
  onboarding: (action: 'state' | 'next' | 'back' | 'skip' | 'restart') => invoke<OnboardingView>('onboarding', { action }),
  onSpeech: (f: (p: SpeechProgress) => void): Promise<UnlistenFn> =>
    listen<SpeechProgress>('speech-progress', (e) => f(e.payload)),
  onOverlay: (f: (m: OverlayModel) => void): Promise<UnlistenFn> =>
    listen<OverlayModel>('overlay-model', (e) => f(e.payload)),
  onBrain: (f: (s: BrainStatus) => void): Promise<UnlistenFn> =>
    listen<BrainStatus>('brain-status', (e) => f(e.payload)),
  fitPopover: (height: number) => invoke<void>('fit_popover', { height }),
  hidePopover: () => invoke<void>('hide_popover'),
  listMics: () => invoke<string[]>('list_mics'),
  micLevel: () => invoke<number | null>('mic_level'),
  onLanguage: (f: (l: Lang) => void): Promise<UnlistenFn> => listen<Lang>('language', (e) => f(e.payload)),
  onSummon: (f: () => void): Promise<UnlistenFn> => listen('summon', () => f()),
}

export type Api = typeof api

export function asAppError(e: unknown): AppError {
  if (e && typeof e === 'object' && 'code' in e) return e as AppError
  return { code: 'generic', detail: typeof e === 'string' ? e : null }
}
