<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api as realApi, asAppError, type Api } from './api'
import BrainLine from './components/BrainLine.vue'
import HistoryView from './components/HistoryView.vue'
import NewVersion from './components/NewVersion.vue'
import ModeSwitch from './components/ModeSwitch.vue'
import AiNext from './components/AiNext.vue'
import OnboardingView from './components/OnboardingView.vue'
import ScopePicker from './components/ScopePicker.vue'
import SettingsPage from './components/SettingsView.vue'
import ShareView from './components/ShareView.vue'
import VoicePicker from './components/VoicePicker.vue'
import { active, activeLine } from './ai'
import { format, langFromLocale, setLang, t } from './i18n'
import { arrive, lean } from './motion/motion'
import OrbView from './motion/OrbView.vue'
import type { Mood } from './motion/orb'
import { question } from './undo/words'
import { emptyAi, type AiView, type BrainStatus, type HistoryEntry, type ModeName, type SettingsView, type TaskInfo } from './types'

// The API is injectable so the tests run without Tauri.
const props = withDefaults(defineProps<{ api?: Api }>(), { api: () => realApi })

type Page = 'home' | 'history' | 'settings' | 'share'
const page = ref<Page>('home')
const modes = ref<ModeName[]>(['dry-run', 'background', 'guide', 'drive'])
const gated = ref<ModeName[]>(['drive'])
const mode = ref<ModeName>('dry-run')
const tasks = ref<TaskInfo[]>([])
const brain = ref<BrainStatus>({ state: 'checking' })
const error = ref<{ key: string; detail: string | null } | null>(null)
const scope = ref<'screen' | 'app'>('screen')
const appName = ref('')
const view = ref<SettingsView | null>(null)
const ai = ref<AiView>(emptyAi)
const onboarding = ref(false)
const unlisten: Array<() => void> = []
const text = ref('')
const listening = ref(false)
const live = ref(false)
const submitting = ref(false)
const previous = ref<number | undefined>()
const targetApp = computed(() => scope.value === 'app' ? appName.value.trim() : null)
/** The task whose heard words are being fixed in the box. */
const fixing = ref<number>()
const beforeModelChange = ref<number>()
const canContinue = computed(() => latest.value?.text && latest.value.id !== beforeModelChange.value &&
  latest.value.mode === mode.value &&
  (latest.value.app ?? null) === targetApp.value && !listening.value)
const correction = computed(() => previous.value ?? (
  canContinue.value && latest.value?.state === 'running' ? latest.value.id : undefined
))
let recordingEpoch = 0
const input = ref<HTMLInputElement | null>(null)
const card = ref<HTMLElement | null>(null)
const latest = computed(() => tasks.value[tasks.value.length - 1] ?? null)
/** The latest words were cut or unsure: they wait for Enter. */
/** The undo shortcut, only when it works on this computer. */
const undoKeys = computed(() => (view.value?.undo_hotkey.state === 'global' ? view.value.undo_display : ''))
const waiting = computed(() => !!latest.value?.heard && latest.value.heard.status !== 'run')
/** "Undo that?" still shows; after a few seconds its button goes too. */
const asking = ref(false)
const tail = computed(() => latest.value?.lines.slice(-6).join('\n') ?? '')
// The waveform while the microphone is open. The level is sampled every 50 ms;
// every frame eases towards it (fast up, slower down) and a wave travels
// across the bars, so the motion is continuous and follows how loud it is.
const BARS = 28
const scales = ref<number[]>(Array(BARS).fill(0.12))
const silent = ref(false)
/** The microphone's level, for the orb. */
const loud = ref(0)
const examples = ref(false)
let poll: ReturnType<typeof setInterval> | null = null
let frame = 0
let target = 0
let env = 0
let phase = 0
let last = 0
let startedAt = 0
let heardAny = false
const raf = (cb: FrameRequestCallback) =>
  typeof requestAnimationFrame === 'function' ? requestAnimationFrame(cb) : (setTimeout(() => cb(performance.now()), 16) as unknown as number)
const cancelRaf = (id: number) => (typeof cancelAnimationFrame === 'function' ? cancelAnimationFrame(id) : clearTimeout(id))
function draw(now: number) {
  const dt = Math.min(0.1, last ? (now - last) / 1000 : 0.016)
  last = now
  env += (target - env) * (1 - Math.exp(-dt * (target > env ? 18 : 6)))
  phase += dt * (3 + env * 6)
  scales.value = scales.value.map((_, i) => 0.12 + env * 0.88 * (0.5 + 0.5 * Math.sin(phase + i * 0.5)) ** 2 * (0.6 + 0.4 * Math.sin(i * 1.7 + 1)))
  frame = raf(draw)
}
function startLevels() {
  stopLevels()
  target = env = phase = last = 0
  heardAny = false
  startedAt = Date.now()
  const epoch = recordingEpoch
  poll = setInterval(async () => {
    const level = await props.api.micLevel().catch(() => undefined)
    if (level === undefined) return
    if (epoch !== recordingEpoch) return
    if (level === null) {
      live.value = false
      listening.value = false
      stopLevels()
      return
    }
    target = loud.value = level
    if (target > 0.08) heardAny = true
    // Only a microphone that has heard nothing since the press is called silent:
    // a pause, or the end of what was said, is not.
    silent.value = !heardAny && Date.now() - startedAt > 1500
  }, 50)
  frame = raf(draw)
}
function stopLevels() {
  recordingEpoch++
  if (poll) clearInterval(poll)
  poll = null
  if (frame) cancelRaf(frame)
  frame = 0
  silent.value = false
}

function submit() {
  const v = text.value.trim()
  if (!v || submitting.value || listening.value) return
  void ask(v)
}

function validScope(m: ModeName) {
  if (targetApp.value === '' || (m === 'background' && !targetApp.value)) {
    fail(m === 'background' ? 'error.pick_app' : 'error.private_app', null)
    return false
  }
  return true
}

async function followUp() {
  const task = latest.value
  if (!task || !canContinue.value) return
  previous.value = task.id
  if (task.state === 'running') await props.api.stopTask(task.id)
  focusInput()
}

// The round button: send what was typed, else start or stop listening.
async function mic(continuous = false) {
  if (submitting.value) return
  if (text.value.trim()) return submit()
  page.value = 'home'
  error.value = null
  if (listening.value) {
    submitting.value = true
    try {
      await props.api.pttRelease()
      live.value = false
      listening.value = false
      stopLevels()
    } finally {
      submitting.value = false
    }
    return
  }
  if (!validScope(mode.value)) return
  submitting.value = true
  try {
    const epoch = recordingEpoch
    const parent = correction.value
    await props.api.setContext(mode.value, targetApp.value)
    if (epoch !== recordingEpoch) return
    if (continuous) await props.api.pttPress(parent, true)
    else await props.api.pttPress(parent)
    if (epoch !== recordingEpoch) {
      await props.api.hidePopover()
      return
    }
    live.value = continuous
    previous.value = undefined
    listening.value = true
    startLevels()
  } catch (e) {
    const err = asAppError(e)
    fail('error.' + err.code, err.detail)
  } finally {
    submitting.value = false
  }
}

async function hideBar() {
  recordingEpoch++
  if (listening.value) {
    live.value = false
    listening.value = false
    stopLevels()
  }
  await props.api.hidePopover()
}

// The orb says how the last task ended for a moment, then rests.
const ended = ref<'done' | 'failed' | null>(null)
let rest: ReturnType<typeof setTimeout> | undefined
const mood = computed<Mood>(() => (listening.value ? 'listening' : latest.value?.state === 'running' ? 'running' : ended.value ?? 'idle'))
watch(() => [latest.value?.id, latest.value?.state] as const, ([id, state], [was, before]) => {
  clearTimeout(rest)
  ended.value = id === was && before === 'running' && (state === 'done' || state === 'failed') ? state : null
  if (ended.value) rest = setTimeout(() => (ended.value = null), 4000)
})
const round = ref<HTMLElement | null>(null)
let upright: (() => void) | undefined
watch([page, onboarding], () => void nextTick(() => arrive(card.value?.querySelectorAll(':scope > .chips > *, :scope > .reply, :scope > .panel'))))
watch(examples, (on) => on && void nextTick(() => arrive(card.value?.querySelectorAll('[data-testid="say-list"] > *'))))

function focusInput() {
  void nextTick(() => input.value?.focus())
}

// The window follows the card's height.
let observer: ResizeObserver | null = null
function watchSize() {
  if (!card.value || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(() => {
    if (card.value) void props.api.fitPopover(Math.ceil(card.value.getBoundingClientRect().height) + 16)
  })
  observer.observe(card.value)
}

/** Words that only sound like an undo: a quiet question, and the box stays as it is (as on the Mac). */
const quiet = (task: TaskInfo) => !!task.heard?.heard && /^(undo|cancel)/.test(task.heard.text)

/** Puts words in the box: by itself what was probably meant, on Edit the words as heard. Enter runs them, never this. */
function editHeard(task: TaskInfo, words = task.heard!.heard ?? task.heard!.text) {
  text.value = words
  fixing.value = task.id
  focusInput()
}

/** The button beside "Undo that?". What is typed is not part of the answer. */
async function answerHeard(task: TaskInfo) {
  if (submitting.value) return
  submitting.value = true
  error.value = null
  try {
    await props.api.ask(task.heard!.text, mode.value, targetApp.value, task.id, true)
  } catch (e) {
    const err = asAppError(e)
    fail('error.' + err.code, err.detail)
  } finally {
    submitting.value = false
  }
}

function upsert(task: TaskInfo) {
  // A newer task: there is nothing left to fix.
  if (fixing.value !== undefined && task.id > fixing.value) fixing.value = undefined
  const i = tasks.value.findIndex((x) => x.id === task.id)
  if (i >= 0) tasks.value[i] = task
  else {
    tasks.value.push(task)
    tasks.value.sort((a, b) => a.id - b.id)
  }
  if (task.state !== 'running') void props.api.aiView() // today's counts
  // Nothing ran: the words wait in the box, unless something is typed there.
  if (task.state !== 'running' && task.heard && task.heard.status !== 'run' && !quiet(task) && !text.value.trim()) {
    page.value = 'home'
    editHeard(task, task.heard.text)
  }
  // The backend let go of the microphone (60 s cap, or the task ended): so does the bar.
  if (listening.value && !live.value && latest.value?.id === task.id && task.state !== 'running') {
    listening.value = false
    stopLevels()
  }
}

function fail(key: string, detail: string | null) {
  error.value = { key, detail }
  // Nothing is sent before the disclosure is accepted: show it.
  if (key === 'error.consent') page.value = 'share'
}

async function ask(request: string, modeOverride?: string) {
  if (submitting.value) return
  error.value = null
  page.value = 'home'
  const m = (modeOverride ?? mode.value) as ModeName
  if (!validScope(m)) return
  submitting.value = true
  try {
    const heard = modeOverride ? undefined : fixing.value
    const parent = modeOverride ? undefined : correction.value
    if (heard !== undefined) await props.api.ask(request, m, targetApp.value, heard, true)
    else if (parent !== undefined) await props.api.ask(request, m, targetApp.value, parent)
    else await props.api.ask(request, m, targetApp.value)
    previous.value = fixing.value = undefined
    if (!modeOverride && text.value.trim() === request) text.value = ''
    // Drive uses the real mouse and keyboard on the user's app: get out of its
    // way so that app is in front again. Ctrl+Space brings the bar back; the
    // overlay shows progress meanwhile.
    if (m === 'drive') await props.api.hidePopover()
  } catch (e) {
    const err = asAppError(e)
    fail('error.' + err.code, err.detail)
  } finally {
    submitting.value = false
  }
}

function again(e: HistoryEntry) {
  page.value = 'home'
  previous.value = undefined
  if (e.app) {
    scope.value = 'app'
    appName.value = e.app
  }
  void ask(e.text, e.mode)
}

async function retry() {
  brain.value = { state: 'checking' }
  brain.value = await props.api.brainStatus(true)
}

function setAi(v: AiView) {
  const key = (l: AiView['list']) => `${active(l)?.id} ${active(l)?.model}`
  // Another AI: what the last one was told is not carried over to it.
  if (ai.value.list && key(ai.value.list) !== key(v.list)) {
    beforeModelChange.value = latest.value?.id
    previous.value = undefined
  }
  ai.value = v
}

function applyView(v: SettingsView) {
  view.value = v
  // Drive is listed always, but only usable while the user allows it.
  const drive = v.drive_available && v.settings.drive_consent
  gated.value = drive ? [] : ['drive']
  if (!drive && mode.value === 'drive') mode.value = 'background'
  if (v.settings.language) setLang(v.settings.language)
}

// An emptied box is a new request.
watch(text, (v) => {
  if (!v.trim()) fixing.value = undefined
})

// The talk key uses the popover's current mode and app.
watch([mode, scope, appName], () => {
  previous.value = undefined
  void props.api.setContext(mode.value, targetApp.value)
})

onMounted(async () => {
  watchSize()
  if (round.value) upright = lean(round.value)
  window.addEventListener('focus', focusInput)
  unlisten.push(await props.api.onTask(upsert), await props.api.onBrain((s) => (brain.value = s)), await props.api.onSummon(focusInput), await props.api.onAi(setAi),
    await props.api.onOverlay((m) => (asking.value = !!m.question)))
  // The webview's language is the OS display language (also on Windows).
  const boot = await props.api.boot(navigator.language)
  setLang(boot.lang ?? langFromLocale(navigator.language))
  modes.value = boot.modes
  brain.value = boot.brain
  tasks.value = await props.api.listTasks()
  setAi(await props.api.aiView())
  applyView(await props.api.settingsGet())
  const settings = view.value!.settings
  mode.value = settings.default_mode as ModeName
  if (settings.private_app || mode.value === 'background') {
    scope.value = 'app'
    appName.value = settings.private_app
  }
  onboarding.value = !settings.onboarded
})
onBeforeUnmount(() => {
  unlisten.forEach((f) => f())
  observer?.disconnect()
  clearTimeout(rest)
  upright?.()
  stopLevels()
  window.removeEventListener('focus', focusInput)
})
</script>

<template>
  <main class="app bar-ui" @keydown.esc="hideBar">
    <div ref="card" class="card">
      <form class="bar" @submit.prevent="submit">
        <OrbView :mood="mood" :level="loud" />
        <div v-if="listening" class="wave" data-testid="wave" aria-hidden="true">
          <span v-for="(k, i) in scales" :key="i" :style="{ transform: 'scaleY(' + k + ')' }" />
        </div>
        <input
          v-show="!listening"
          ref="input"
          v-model="text"
          type="text"
          maxlength="4000"
          :placeholder="listening ? t('bar.listening') : t('bar.placeholder')"
          :aria-label="t('ask.placeholder')"
          :disabled="onboarding"
        />
        <button
          type="button"
          class="icon-btn"
          data-nav="settings"
          :disabled="listening || submitting"
          :class="{ on: page === 'settings' }"
          :title="t('nav.settings')"
          :aria-label="t('nav.settings')"
          @click="page = page === 'settings' ? 'home' : 'settings'"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></svg>
        </button>
        <button
          ref="round"
          type="button"
          class="round"
          data-testid="mic"
          :class="{ listening, send: !!text.trim() }"
          :aria-label="text.trim() ? t('ask.send') : listening ? t('bar.stop_listening') : t('bar.mic')"
          :disabled="onboarding || submitting"
          @click="mic()"
        >
          <svg v-if="text.trim()" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" /></svg>
          <svg v-else viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>
        </button>
      </form>
      <p v-if="listening && silent" class="error" role="status" data-testid="silent">{{ t('voice.silent') }}</p>
      <NewVersion :api="props.api" :on="view?.settings.tell_new_version ?? false" />

      <OnboardingView
        v-if="onboarding && view"
        class="panel"
        :api="props.api"
        :view="view"
        :ai="ai"
        :brain="brain"
        @settings="applyView"
        @finished="onboarding = false"
      />
      <template v-else>
        <template v-if="page === 'home'">
          <p v-if="live" role="status" data-testid="live-status">{{ t('bar.live_status') }}</p>
          <div v-if="!listening" class="chips">
            <button type="button" class="chip" data-testid="ai-chip" @click="page = 'settings'">
              <span class="chip-k">AI</span> {{ activeLine(ai, !ai.own && brain.state === 'connected') }}
            </button>
            <VoicePicker :api="props.api" :view="view" @changed="applyView" />
            <ModeSwitch v-model="mode" :modes="modes" :gated="gated" />
            <button v-if="mode !== 'drive' && !text.trim()" type="button" class="chip" data-testid="live-voice"
              :title="t('bar.live_status')" :disabled="submitting" @click="mic(true)">{{ t('bar.live') }}</button>
            <button type="button" class="chip" data-testid="undo-button" :title="t('bar.undo.title')" @click="props.api.undoShow()">
              {{ t('bar.undo') }}<span v-if="undoKeys" class="chip-k"> {{ undoKeys }}</span>
            </button>
            <button type="button" class="chip" data-nav="overview" @click="props.api.overviewOpen()">{{ t('over.open') }}</button>
            <button type="button" class="chip" data-nav="history" @click="page = 'history'">{{ t('nav.history') }}</button>
            <button type="button" class="chip" data-testid="say" :aria-expanded="examples" @click="examples = !examples">{{ t('say.title') }}</button>
          </div>
          <section v-if="examples && !listening" class="task" data-testid="say-list" :aria-label="t('say.title')">
            <div v-for="n in 6" :key="n" class="row"><span>“{{ t('say.' + n) }}”</span> <small class="muted">{{ t('say.does.' + n) }}</small></div>
            <small class="muted">{{ t('say.note') }}</small>
          </section>
          <ScopePicker v-if="!listening" v-model:scope="scope" v-model:app="appName" :api="props.api" />
          <AiNext v-if="!listening" :api="props.api" :ai="ai" @open="page = 'settings'" />
          <p v-if="error" class="error" role="alert">
            {{ t(error.key) }}<template v-if="error.detail"> <small>{{ error.detail }}</small></template>
          </p>
          <section v-if="latest" class="task reply" :data-state="latest.state">
            <div class="row">
              <span class="reply-title">{{ latest.heard ? format('heard.said', { text: latest.heard.heard ?? latest.heard.text }) : latest.text || t('bar.voice_task') }}</span>
              <button v-if="latest.heard && fixing !== latest.id" type="button" class="chip" data-testid="heard-edit"
                :title="t('heard.edit_title')" @click="editHeard(latest)">{{ t('heard.edit') }}</button>
              <span v-if="!waiting" :class="'state-' + latest.state">{{ t('tasks.state.' + latest.state) }}</span>
              <button v-if="canContinue && !waiting && fixing === undefined && previous === undefined" type="button" class="chip" data-testid="follow-up" @click="followUp">
                {{ t(latest.state === 'running' ? 'bar.redirect' : 'bar.follow_up') }}
              </button>
              <button v-if="latest.state === 'running'" type="button" class="chip" data-testid="stop-task" @click="props.api.stopTask(latest.id)">{{ t('tasks.stop') }}</button>
            </div>
            <p v-if="latest.state === 'running' && latest.paused" role="alert" data-testid="paused">
              {{ t('tasks.paused') }}
              <button type="button" class="chip" data-testid="continue-task" @click="props.api.continueTask(latest.id)">{{ t('tasks.continue') }}</button>
            </p>
            <p v-if="waiting && quiet(latest)" role="status" data-testid="heard-ask">
              {{ format('heard.nothing_ran', { question: question(latest.heard!.text) }) }}
              <button v-if="asking" type="button" class="chip" data-testid="heard-yes" :disabled="submitting" @click="answerHeard(latest)">{{ t('heard.yes') }}</button>
            </p>
            <p v-else-if="waiting" class="error" role="alert" data-testid="heard-note">{{ t('heard.' + latest.heard!.status) }}</p>
            <p v-else-if="fixing === latest.id" role="status">{{ t('heard.fixing') }}</p>
            <p v-else-if="correction !== undefined && previous === undefined" role="status">{{ t('bar.steer') }}</p>
            <p v-if="previous !== undefined" role="status">
              {{ t('bar.context') }}
              <button type="button" class="chip" @click="previous = undefined">{{ t('bar.new_task') }}</button>
            </p>
            <p v-if="latest.error" class="error"><small>{{ latest.error }}</small></p>
            <pre v-if="tail">{{ tail }}</pre>
          </section>
          <BrainLine v-if="brain.state !== 'connected' && brain.state !== 'started'" :status="brain" @retry="retry" />
        </template>
        <div v-else class="panel">
          <button type="button" class="chip back" data-nav="home" @click="page = 'home'">← {{ t('bar.back') }}</button>
          <HistoryView v-if="page === 'history'" :api="props.api" @again="again" />
          <SettingsPage
            v-else-if="page === 'settings' && view"
            :api="props.api"
            :view="view"
            :ai="ai"
            :brain="brain"
            @changed="applyView"
            @share="page = 'share'"
            @restart-onboarding="props.api.onboarding('restart').then(() => (onboarding = true))"
          />
          <ShareView v-else-if="page === 'share' && view" :api="props.api" :view="view" :ai="ai" @accepted="(v) => { applyView(v); page = 'home' }" />
        </div>
      </template>
    </div>
  </main>
</template>
