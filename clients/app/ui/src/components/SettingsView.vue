<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import type { Api } from '../api'
import { voiceStays } from '../ai'
import { comboFromEvent } from '../shortcut'
import { format, langFromLocale, setLang, t } from '../i18n'
import type { AiView, BrainStatus, Lang, NotesAnswer, SettingsView, SpeechProgress, SpeechStatus } from '../types'
import type { AiApi } from './AiDetail.vue'
import AiModels from './AiModels.vue'
import NeverTouch from './NeverTouch.vue'

type SettingsApi = AiApi & Pick<
  Api,
  | 'aiView' | 'settingsSet' | 'speechStatus' | 'speechInstall'
  | 'speechCancel' | 'speechRemove' | 'onSpeech' | 'notes' | 'historyClear' | 'listApps'
>
const props = defineProps<{ api: SettingsApi; view: SettingsView; ai: AiView; brain: BrainStatus }>()
const emit = defineEmits<{ changed: [SettingsView]; share: []; restartOnboarding: [] }>()

const s = computed(() => props.view.settings)
const message = ref('')
const recording = ref<'talk' | 'undo' | null>(null)
const speech = ref<SpeechStatus | null>(null)
const progress = reactive<Record<string, number>>({})
const speechError = ref('')
const notes = ref<NotesAnswer | null>(null)
const EVERY_APP = '*' // app_notes.py
const noteApp = ref('')
const noteText = ref('')
const notesError = ref('')
const askDrive = ref(false)
let stopSpeech: (() => void) | undefined

async function set(patch: Record<string, unknown>) {
  try {
    emit('changed', await props.api.settingsSet(patch))
    message.value = t('settings.saved')
    if ('language' in patch) setLang((patch.language as Lang) || langFromLocale(navigator.language))
  } catch (e) {
    message.value = `${t('settings.error')}: ${String(e)}`
  }
}

async function setDrive(on: boolean) {
  askDrive.value = false
  await set({ drive_consent: on })
}

// Shortcut recorder: the next key combination becomes that shortcut.
function onKey(e: KeyboardEvent) {
  if (!recording.value) return
  e.preventDefault()
  if (e.key === 'Escape') {
    recording.value = null
    return
  }
  const combo = comboFromEvent(e)
  if (!combo) return
  const key = recording.value === 'undo' ? 'undo_shortcut' : 'talk_shortcut'
  recording.value = null
  void set({ [key]: combo })
}

async function refreshSpeech() {
  try {
    speech.value = await props.api.speechStatus()
  } catch (e) {
    speechError.value = String(e)
  }
}
async function download(model: string) {
  speechError.value = ''
  progress[model] = 0
  try {
    await props.api.speechInstall(model)
  } catch (e) {
    delete progress[model]
    speechError.value = String(e)
  }
}
function onSpeech(p: SpeechProgress) {
  if (p.state === 'progress') progress[p.model] = p.fraction
  else {
    delete progress[p.model]
    if (p.state === 'error') speechError.value = p.detail
    void refreshSpeech()
  }
}
// Why on-device speech can't run here. Then no model is offered: a download
// would not help. Typing works, and no hosted service takes over.
const PROBLEMS = { 'needs-runtime': 'stt.needs_runtime', 'needs-vc-runtime': 'stt.needs_vc', blocked: 'stt.blocked', broken: 'stt.broken', unavailable: 'stt.unavailable' } as const
const speechProblem = computed(() => {
  const state = speech.value?.runtime.state
  return state && state !== 'ready' ? t(PROBLEMS[state]) : ''
})
function size(id: string): string {
  const mb = props.view?.speech_models_mb[props.view.speech_models.indexOf(id)]
  return mb ? `${mb} MB` : ''
}
const ready = (m: string) => speech.value?.models.some(([id, ok]) => id === m && ok) ?? false
const sttMode = computed({
  get: () => (s.value.stt === '' ? 'default' : s.value.stt === 'whisper-local' ? 'whisper' : 'model'),
  set: (v: string) => {
    if (v === 'default') void set({ stt: '' })
    else if (v === 'whisper') void set({ stt: 'whisper-local' })
    else void set({ stt: props.view.speech_models.find(ready) ?? '' })
  },
})

async function loadNotes() {
  try {
    notes.value = await props.api.notes('list')
  } catch (e) {
    notesError.value = String(e)
  }
}
async function addNote() {
  notesError.value = ''
  try {
    const a = await props.api.notes('add', noteApp.value.trim() || EVERY_APP, noteText.value)
    notes.value = a
    if (!a.ok) notesError.value = a.error ?? ''
    else noteText.value = ''
  } catch (e) {
    notesError.value = String(e)
  }
}
async function removeNotes(app: string) {
  notes.value = await props.api.notes('remove', app)
}
async function clearHistory() {
  await props.api.historyClear()
  message.value = t('privacy.history_cleared')
}

onMounted(async () => {
  window.addEventListener('keydown', onKey, true)
  stopSpeech = await props.api.onSpeech(onSpeech)
  void refreshSpeech()
  void loadNotes()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true)
  stopSpeech?.()
})
</script>

<template>
  <section class="settings" data-testid="settings">
    <p v-if="message" class="muted" role="status" data-testid="settings-message">{{ message }}</p>

    <h2>{{ t('settings.models') }}</h2>
    <AiModels :api="api" :ai="ai" :brain="brain" />

    <h2>{{ t('settings.voice') }}</h2>
    <label>{{ t('voice.talk_key') }}</label>
    <div class="row2">
      <code data-testid="talk-key">{{ view.talk_display }}</code>
      <button type="button" data-testid="record" @click="recording = recording === 'talk' ? null : 'talk'">
        {{ recording === 'talk' ? t('voice.recording') : t('voice.record') }}
      </button>
      <button type="button" @click="set({ talk_shortcut: view.default_talk })">{{ t('voice.reset') }}</button>
    </div>
    <label>{{ t('undo.key') }}</label>
    <div class="row2">
      <code data-testid="undo-key">{{ view.undo_display || t('undo.key.off') }}</code>
      <button type="button" data-testid="record-undo" @click="recording = recording === 'undo' ? null : 'undo'">
        {{ recording === 'undo' ? t('voice.recording') : t('voice.record') }}
      </button>
      <button type="button" @click="set({ undo_shortcut: view.default_undo })">{{ t('voice.reset') }}</button>
      <button v-if="view.undo_display" type="button" data-testid="undo-off" @click="set({ undo_shortcut: '' })">{{ t('undo.key.turn_off') }}</button>
    </div>
    <p v-if="view.undo_hotkey.state === 'failed'" class="error" role="alert">{{ format('undo.key.failed', { detail: view.undo_hotkey.detail }) }}</p>
    <p class="muted">{{ format('undo.key.hint', { phrase: t('undo.phrase') }) }}</p>
    <label class="check"><input type="checkbox" :checked="s.voice_on" @change="set({ voice_on: ($event.target as HTMLInputElement).checked })" /> {{ t('voice.speak') }}</label>
    <p class="muted">{{ t('voice.speak.hint') }}</p>
    <label v-if="s.voice_on" for="rate">{{ t('voice.rate') }}</label>
    <input v-if="s.voice_on" id="rate" type="range" min="0.1" max="1" step="0.05" :value="s.voice_rate" @change="set({ voice_rate: Number(($event.target as HTMLInputElement).value) })" />
    <p class="muted">{{ format('voice.mic', { name: view.mic }) }}</p>

    <h3>{{ t('stt.title') }}</h3>
    <div class="radios" role="radiogroup">
      <label><input type="radio" name="stt" value="default" :checked="sttMode === 'default'" @change="sttMode = 'default'" /> {{ t('stt.default') }}</label>
      <label><input type="radio" name="stt" value="model" :checked="sttMode === 'model'" @change="sttMode = 'model'" /> {{ t('stt.local_model') }}</label>
      <label><input type="radio" name="stt" value="whisper" :checked="sttMode === 'whisper'" @change="sttMode = 'whisper'" /> {{ t('stt.whisper') }}</label>
    </div>
    <p class="muted" data-testid="stt-note">{{ voiceStays(view.voice_local, ai) ? t('stt.local.note') : t('stt.cloud.note') }}</p>
    <label for="lang">{{ t('stt.language') }}</label>
    <select id="lang" :value="s.stt_language" @change="set({ stt_language: ($event.target as HTMLSelectElement).value })">
      <option v-for="c in view.stt_languages" :key="c" :value="c">{{ c === '' ? t('stt.language.auto') : c }}</option>
    </select>
    <label for="words">{{ t('stt.words') }}</label>
    <input id="words" type="text" maxlength="1000" :placeholder="t('stt.words.example')" :value="s.stt_words" @change="set({ stt_words: ($event.target as HTMLInputElement).value.trim() })" />
    <p class="muted">{{ t('stt.words.hint') }}</p>
    <h4>{{ t('stt.models') }}</h4>
    <p v-if="speechProblem" class="muted" role="status" data-testid="speech-problem">{{ speechProblem }}</p>
    <ul v-if="speech && !speechProblem" class="models" data-testid="speech-models">
      <li v-for="[id] in speech.models" :key="id" :data-model="id">
        <span>{{ id }} <small class="muted">{{ size(id) }}</small></span>
        <span v-if="id in progress">{{ format('stt.progress', { p: Math.round(progress[id]! * 100) }) }}</span>
        <span v-else>{{ ready(id) ? t('stt.ready') : t('stt.missing') }}</span>
        <button v-if="id in progress" type="button" data-action="cancel" @click="api.speechCancel()">{{ t('stt.cancel') }}</button>
        <button v-else-if="!ready(id)" type="button" data-action="download" @click="download(id)">{{ t('stt.download') }}</button>
        <template v-else>
          <button type="button" data-action="use" :disabled="s.stt === id" @click="set({ stt: id })">{{ t('stt.use') }}</button>
          <button type="button" data-action="remove" @click="api.speechRemove(id).then(refreshSpeech)">{{ t('stt.remove') }}</button>
        </template>
      </li>
    </ul>
    <p v-if="speech && !speechProblem && !speech.models.some(([id]) => ready(id))" class="muted" data-testid="speech-first">{{ t('stt.first') }}</p>
    <p v-if="speechError" class="error"><small>{{ speechError }}</small></p>
    <p class="muted">{{ t('stt.restart') }}</p>

    <h2>{{ t('drive.title') }}</h2>
    <section class="drive" data-testid="drive">
      <p>{{ t('drive.explain') }}</p>
      <p>{{ t('drive.takeover') }}</p>
      <p class="muted">{{ t('drive.confirm') }}</p>
      <p v-if="!view.drive_available" data-testid="drive-state">{{ t('drive.unavailable') }}</p>
      <p v-else data-testid="drive-state">{{ s.drive_consent ? t('drive.on') : t('drive.off') }}</p>
      <template v-if="!view.drive_available" />
      <button v-else-if="s.drive_consent" type="button" data-testid="drive-revoke" @click="setDrive(false)">{{ t('drive.revoke') }}</button>
      <button v-else-if="!askDrive" type="button" data-testid="drive-ask" @click="askDrive = true">{{ t('drive.ask') }}</button>
      <div v-else class="row2">
        <button type="button" data-testid="drive-allow" @click="setDrive(true)">{{ t('drive.allow') }}</button>
        <button type="button" data-testid="drive-cancel" @click="askDrive = false">{{ t('drive.cancel') }}</button>
      </div>
    </section>

    <h2>{{ t('settings.brain') }}</h2>
    <label class="check"><input type="checkbox" :checked="s.auto_start_brain" @change="set({ auto_start_brain: ($event.target as HTMLInputElement).checked })" /> {{ t('brain.auto') }}</label>
    <p class="muted">{{ t('brain.auto.hint') }}</p>

    <h2>{{ t('settings.privacy') }}</h2>
    <button type="button" @click="emit('share')">{{ t('privacy.disclosure') }}</button>
    <NeverTouch :api="api" :apps="s.never_touch" :unread="view.never_touch_unread" @change="set({ never_touch: $event })" />
    <h3>{{ t('privacy.notes') }}</h3>
    <p class="muted">{{ t('privacy.notes.hint') }}</p>
    <ul v-if="notes && Object.keys(notes.apps).length" class="notes" data-testid="notes">
      <li v-for="(lines, app) in notes.apps" :key="app">
        <strong>{{ String(app) === EVERY_APP ? t('privacy.notes.every') : app }}</strong>
        <span v-for="l in lines" :key="l" class="muted"> {{ l }}</span>
        <button type="button" @click="removeNotes(String(app))">{{ t('privacy.notes.remove') }}</button>
      </li>
    </ul>
    <p v-else class="muted">{{ t('privacy.notes.none') }}</p>
    <div class="row2">
      <input v-model="noteApp" type="text" maxlength="80" :placeholder="t('privacy.notes.app')" :aria-label="t('privacy.notes.app')" />
      <input v-model="noteText" type="text" maxlength="200" :placeholder="t('privacy.notes.note')" :aria-label="t('privacy.notes.note')" />
      <button type="button" data-testid="note-add" :disabled="!noteText.trim()" @click="addNote">{{ t('privacy.notes.add') }}</button>
    </div>
    <p v-if="notesError" class="error"><small>{{ notesError }}</small></p>
    <button type="button" class="danger" @click="clearHistory">{{ t('privacy.history_clear') }}</button>

    <h2>{{ t('settings.general') }}</h2>
    <label for="ui-lang">{{ t('general.language') }}</label>
    <select id="ui-lang" :value="s.language" @change="set({ language: ($event.target as HTMLSelectElement).value })">
      <option value="">{{ t('general.language.os') }}</option>
      <option value="en">English</option>
      <option value="nl">Nederlands</option>
      <option value="hi" lang="hi">हिन्दी (beta)</option>
      <option value="ta" lang="ta">தமிழ் (beta)</option>
    </select>
    <p v-if="['hi', 'ta'].includes(s.language)" class="muted" data-testid="lang-beta">{{ t('general.language.beta') }}</p>
    <label class="check"><input type="checkbox" :checked="s.launch_at_login" @change="set({ launch_at_login: ($event.target as HTMLInputElement).checked })" /> {{ t('general.login') }}</label>
    <label class="check"><input type="checkbox" data-testid="tell-away" :checked="s.away_notices" @change="set({ away_notices: ($event.target as HTMLInputElement).checked })" /> {{ t('away.tell') }}</label>
    <p class="muted">{{ t('away.tell.hint') }}</p>
    <label class="check"><input type="checkbox" data-testid="tell-version" :checked="s.tell_new_version" @change="set({ tell_new_version: ($event.target as HTMLInputElement).checked })" /> {{ t('version.tell') }}</label>
    <p class="muted">{{ t('version.tell.hint') }}</p>
    <button type="button" @click="emit('restartOnboarding')">{{ t('general.onboarding') }}</button>
  </section>
</template>
