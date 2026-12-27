export type Lang = 'en' | 'nl'
export type ModeName = 'dry-run' | 'background' | 'guide' | 'drive'
export type TaskState = 'running' | 'done' | 'stopped' | 'failed'

export interface TaskInfo {
  id: number
  text: string
  mode: ModeName
  app?: string | null
  state: TaskState
  lines: string[]
  error: string | null
  /** What push to talk heard. Unless it is "run", nothing ran. */
  heard?: { text: string; status: 'run' | 'cut' | 'unsure' } | null
}

export type BrainStatus =
  | { state: 'connected' }
  | { state: 'started' }
  | { state: 'disconnected'; detail: string }
  | { state: 'checking' }

export interface Boot {
  lang: Lang
  fake: boolean
  modes: ModeName[]
  gated: ModeName[]
  backend: string
  brain: BrainStatus
}

/** A refusal from the Rust side: a stable code the UI translates. */
export interface AppError {
  code: 'drive_gated' | 'busy' | 'empty' | 'backend' | 'brain' | 'generic' | 'pick_app' | 'no_apps' | 'consent' | 'mic' | 'drive_owner' | 'drive_unavailable' | 'undo_unavailable' | 'no_receipt'
  detail: string | null
}

export interface AppEntry {
  name: string
  pid: number
}

export type CompanionState = 'idle' | 'listening' | 'thinking' | 'working' | 'paused' | 'error' | 'done'

/** A drawing in points on the overlay's display (origin top left). */
export type Drawing = { id: number } & (
  | { shape: 'circle'; x: number; y: number; r: number; label: string | null }
  | { shape: 'arrow'; x1: number; y1: number; x2: number; y2: number; label: string | null }
  | { shape: 'highlight'; x: number; y: number; w: number; h: number; label: string | null }
  | { shape: 'point'; x: number; y: number; label: string | null }
)

export interface ConfirmView {
  confirm_id: string
  summary: string
  countdown_s: number
  /** The exact action, from a brain that keeps the undo journal. */
  exact?: { class: 'no_effect' | 'undoable' | 'not_undoable' | 'unknown'; action: string; target: string; content: string } | null
}

export interface ReceiptLine {
  text: string
  state: 'done' | 'undone' | 'not done' | 'unclear'
  can_undo: boolean
  approved: boolean
}

export interface Receipt {
  task: string
  request: string
  outcome: string
  provider: string
  local: boolean
  sent: Record<string, number> | null
  started: number
  lines: ReceiptLine[]
  can_undo: number
}

export interface UndoReport {
  task: string
  undone: number
  stopped: boolean
  rows: { action: string; kind: string; outcome: 'undone' | 'conflict' | 'not_possible' | 'unknown'; reason?: string | null; ours?: unknown; now?: unknown }[]
}

/** The receipt window's state (openpa-app-core `receipts.rs`). */
export interface ReceiptsModel {
  receipt: Receipt | null
  blocked: 'final' | 'unclear' | null
  interrupted: Receipt[]
  working: 'last' | 'everything' | 'demo' | null
  report: UndoReport | null
  problem: { code: 'dropped' | 'no_answer' | 'stopped' | 'unavailable' | 'refused'; detail: string | null } | null
  available: boolean
  visible: boolean
  rev: number
}

export type ReceiptAction = 'last' | 'all' | 'interrupted' | 'keep' | 'demo' | 'stop' | 'close'

export const emptyReceipts: ReceiptsModel = {
  receipt: null, blocked: null, interrupted: [], working: null, report: null, problem: null, available: false, visible: false, rev: 0,
}

/** Where the agent last acted (display points); `seq` grows with every action. */
export interface PointerView {
  x: number
  y: number
  action: 'move' | 'click' | 'double' | 'drag' | 'scroll'
  seq: number
}

export interface OverlayModel {
  state: CompanionState
  say: string | null
  drawings: Drawing[]
  confirm: ConfirmView | null
  error: string | null
  pointer: PointerView | null
  display?: [number, number, number, number] | null
  rev: number
}

export const emptyOverlay: OverlayModel = {
  state: 'idle', say: null, drawings: [], confirm: null, error: null, pointer: null, rev: 0,
}

export interface Provider {
  id: string
  name: string
  vendor: string
  key_account: string | null
  default_model: string
  key_hint: string
}

export interface Settings {
  language: '' | 'en' | 'nl'
  onboarded: boolean
  onboarding_step: string
  provider: string
  model: string
  default_mode: string
  talk_shortcut: string
  voice_on: boolean
  voice_rate: number
  stt: string
  stt_language: string
  mic_device: string
  auto_start_brain: boolean
  launch_at_login: boolean
  consent_given: boolean
  consent_recipients: string[]
  private_app: string
  drive_consent: boolean
}

export type HotkeySupport = { state: 'global' } | { state: 'failed'; detail: string }

export interface SettingsView {
  settings: Settings
  recipients: string[]
  consent_covered: boolean
  hotkey: HotkeySupport
  talk_display: string
  drive_available: boolean
  default_talk: string
  voice_local: boolean
  providers: Provider[]
  speech_models: string[]
  stt_languages: string[]
  mic: string
  recording: boolean
}

export type SpeechRuntime = { state: 'ready' } | { state: 'needs-runtime' } | { state: 'unavailable' }
export interface SpeechStatus {
  runtime: SpeechRuntime
  models: [string, boolean][]
}
export type SpeechProgress = { model: string } & (
  | { state: 'progress'; fraction: number }
  | { state: 'ready' }
  | { state: 'error'; detail: string }
)

export interface HistoryEntry {
  uid: string
  text: string
  mode: string
  app: string | null
  state: string
  started_ms: number
  lines: string[]
  error: string | null
}

export interface NotesAnswer {
  ok: boolean
  error: string | null
  app: string | null
  apps: Record<string, string[]>
  enabled: boolean
}

export type ChatgptSignIn = 'missing' | 'chatgpt' | 'api-key' | 'signed-out' | 'unknown'
export interface PermissionRow {
  id: string
  state: 'ok' | 'missing' | 'unknown' | 'info'
}

export type OnboardingStepName = 'agent' | 'share' | 'permissions' | 'voice' | 'practice' | 'done'
export interface OnboardingView {
  flow: { step: OnboardingStepName; seen: OnboardingStepName[]; finished: boolean }
  can_continue: boolean
  can_back: boolean
  can_skip: boolean
  skip_target: OnboardingStepName | null
  may_send: boolean
  can_finish: boolean
  consent_covered: boolean
  permissions_ok: boolean
}

/** A model the ChatGPT plan offers, from the brain's `models --provider chatgpt`. */
export interface CodexModel {
  id: string
  name: string
  vision: boolean
  default: boolean
}

export interface OllamaModel {
  name: string
  vision: boolean
}
