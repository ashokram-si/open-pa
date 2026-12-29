export type Lang = 'en' | 'nl' | 'hi' | 'ta'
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
  /** The screen was locked while it ran: it waits for Continue. */
  paused?: boolean
  /** What push to talk heard. Unless it is "run", nothing ran. */
  heard?: { text: string; status: 'run' | 'cut' | 'unsure'; /** Its own words, when text is what they probably meant. */ heard?: string | null } | null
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
  code: 'drive_gated' | 'busy' | 'empty' | 'backend' | 'brain' | 'generic' | 'pick_app' | 'no_apps' | 'consent' | 'mic' | 'drive_owner' | 'own_brain' | 'drive_unavailable' | 'undo_unavailable' | 'no_receipt' | 'restarting'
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
  exact?: { class: 'no_effect' | 'undoable' | 'not_undoable' | 'unknown'; action: string; target: string; content: string; parts?: SaidPart[] } | null
}

/** A sentence by its key, with names for its blanks. The English text stays the fallback. */
export interface Said {
  key: string
  with: Record<string, string>
}

export interface SaidPart {
  text: string
  say?: Said
}

export interface ReceiptLine {
  text: string
  say?: Said
  state: 'done' | 'undone' | 'not done' | 'unclear'
  can_undo: boolean
  approved: boolean
}

/** `usd` for the `reported` requests; `plan`: toward a plan; `unknown`: no price named. */
export interface Cost {
  usd: number
  reported: number
  plan: number
  unknown: number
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
  /** The receipt as a text to save; `holds` is what to warn about. */
  file?: { name: string; text: string; holds: ('text' | 'files')[] }
  /** Only as the AI services said it; absent: no line. */
  cost?: Cost
  /** Only a cut-off task: it may be started again. */
  again?: boolean
}

export interface UndoReport {
  task: string
  undone: number
  stopped: boolean
  rows: { action: string; kind: string; outcome: 'undone' | 'conflict' | 'not_possible' | 'unknown'; reason?: string | null; say?: Said | null; ours?: unknown; now?: unknown }[]
}

/** The receipt window's state (openpa-app-core `receipts.rs`). */
export interface ReceiptsModel {
  /** The undo shortcut was pressed; `shown`: this card asks. */
  asking: 'waiting' | 'shown' | null
  receipt: Receipt | null
  blocked: 'final' | 'unclear' | null
  interrupted: Receipt[]
  working: 'last' | 'everything' | 'demo' | null
  report: UndoReport | null
  problem: { code: 'dropped' | 'no_answer' | 'stopped' | 'unavailable' | 'refused' | 'busy' | 'no_preview'; detail: string | null } | null
  /** What the demo said while it ran. */
  said: SaidPart[]
  available: boolean
  visible: boolean
  rev: number
  /** The undo shortcut, while it works. */
  keys: string | null
}

export type ReceiptAction = 'last' | 'all' | 'asked' | 'interrupted' | 'keep' | 'again' | 'demo' | 'stop' | 'close'

export const emptyReceipts: ReceiptsModel = {
  asking: null, keys: null, receipt: null, blocked: null, interrupted: [], working: null, report: null, problem: null, said: [], available: false, visible: false, rev: 0,
}

/** Where the agent last acted (display points); `seq` grows with every action. */
export interface PointerView {
  x: number
  y: number
  action: 'move' | 'click' | 'double' | 'drag' | 'scroll'
  seq: number
}

/** "Undo that?" beside the pointer; `at`: 0 to 1 each way on the display. */
export interface QuestionView {
  text: string
  keys: string | null
  at: [number, number] | null
}

export interface OverlayModel {
  state: CompanionState
  say: string | null
  drawings: Drawing[]
  confirm: ConfirmView | null
  error: string | null
  pointer: PointerView | null
  question?: QuestionView | null
  display?: [number, number, number, number] | null
  rev: number
}

export const emptyOverlay: OverlayModel = {
  state: 'idle', say: null, drawings: [], confirm: null, error: null, pointer: null, rev: 0,
}

export interface Settings {
  never_touch: string[]
  tell_new_version: boolean
  version_seen: string
  language: '' | Lang
  onboarded: boolean
  onboarding_step: string
  default_mode: string
  talk_shortcut: string
  undo_shortcut: string
  voice_on: boolean
  voice_rate: number
  stt: string
  stt_language: string
  stt_words: string
  mic_device: string
  auto_start_brain: boolean
  launch_at_login: boolean
  away_notices: boolean
  consent_given: boolean
  private_app: string
  drive_consent: boolean
}

/** A newer version and the address of its page. */
export interface NewVersion { version: string; url: string }

export type HotkeySupport = { state: 'global' } | { state: 'off' } | { state: 'failed'; detail: string }

export interface SettingsView {
  settings: Settings
  hotkey: HotkeySupport
  talk_display: string
  undo_hotkey: HotkeySupport
  undo_display: string
  default_undo: string
  drive_available: boolean
  default_talk: string
  voice_local: boolean
  speech_models: string[]
  /** Download sizes, in the order of speech_models. */
  speech_models_mb: number[]
  stt_languages: string[]
  mic: string
  recording: boolean
  /** The saved list of apps never touched can't be read; every app counts as listed. */
  never_touch_unread: boolean
}

export type SpeechRuntime = { state: 'ready' | 'needs-runtime' | 'needs-vc-runtime' | 'blocked' | 'broken' | 'unavailable' }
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

export interface PermissionRow {
  id: string
  state: 'ok' | 'missing' | 'unknown' | 'info'
}

export type OnboardingStepName = 'demo' | 'agent' | 'share' | 'permissions' | 'voice' | 'practice' | 'done'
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

/** One AI of the user's list (openpa-protocol `providers.rs`). */
export interface AiRoute {
  id: string
  /** Who gets the screen: shown word for word, and sent back unchanged with the yes. */
  receiver: string
  kind: 'local' | 'signed_in' | 'free' | 'paid'
  enabled: boolean
  ready: boolean
  status: string
  accepted: boolean
  leaves_computer: boolean
  model: string
  vision: boolean
  needs_key: boolean
  has_key: boolean
  requests_today: number
  requests_per_day: number | null
  usd_today: number
  usd_per_day: number | null
  usd_in: number | null
  usd_out: number | null
  price_from: 'user' | 'list' | null
  base_url: string | null
  tier: string | null
  region_ok: boolean
  /** Its free models may keep and train on what is sent. Absent or null: not a choice here. */
  training?: boolean | null
  warning: string
}

export interface AiVoice {
  id: string
  job: string
  receiver: string
  accepted: boolean
  in_use: boolean
  key_env: string | null
  requests_today: number
}

export interface AiState {
  active: boolean
  routes: AiRoute[]
  voice: AiVoice[]
  usual_requests: number
  spending_unknown: boolean
}

export interface AiChecked {
  id: string
  status: string
  message: string
  memory_gb?: number
  models?: { name: string; size_gb: number; vision: boolean; fits: boolean }[]
  suggested?: { name: string; size_gb: number; installed: boolean }
}

/** The AI list as the shell knows it (openpa-app-core `ai.rs`). Never a key. */
export interface AiView {
  own: boolean
  list: AiState | null
  checked: Record<string, AiChecked>
  checking: string[]
  download: { model: string; state: 'downloading' | 'done' | 'failed' | 'cancelled'; doing: string; share: number | null } | null
  problem: string | null
  /** The AIs with a key in the credential store. */
  saved: string[]
  known: { id: string; key: string | null; key_page: string | null }[]
}

export const emptyAi: AiView = { own: false, list: null, checked: {}, checking: [], download: null, problem: null, saved: [], known: [] }

export interface KeyAnswer {
  saved: boolean
  status: string
  message: string
}
