<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { voiceStays } from '../ai'
import type { Api } from '../api'
import { asAppError } from '../api'
import { format, said, t } from '../i18n'
import type { AiView, BrainStatus, OnboardingStepName, OnboardingView, PermissionRow, ReceiptsModel, SettingsView, TaskInfo } from '../types'
import { arrive } from '../motion/motion'
import { emptyReceipts } from '../types'
import { problem } from '../undo/words'
import type { AiApi } from './AiDetail.vue'
import AiModels from './AiModels.vue'
import ShareView from './ShareView.vue'

// First run: our own demo (sample files, no AI, key or permission), then Agent, What is sent, Permissions, Voice, Practice, Done. The
// backend holds the order and the gates (the disclosure and the permissions
// page cannot be skipped); this view only shows them.
type OnbApi = AiApi & Pick<
  Api,
  | 'onboarding' | 'settingsSet' | 'acceptConsent' | 'aiView'
  | 'permissionsCheck' | 'ask' | 'onTask' | 'receiptsModel' | 'onReceipts' | 'undoOpen'
>
const props = defineProps<{ api: OnbApi; view: SettingsView; ai: AiView; brain: BrainStatus }>()
const emit = defineEmits<{ settings: [SettingsView]; finished: [] }>()

const STEPS: OnboardingStepName[] = ['demo', 'agent', 'share', 'permissions', 'voice', 'practice', 'done']
const flow = ref<OnboardingView | null>(null)
const perms = ref<PermissionRow[]>([])
const undoLine = computed(() =>
  props.view.undo_hotkey.state === 'global' && props.view.undo_display
    ? format('onb.done.undo.keys', { keys: props.view.undo_display })
    : t('onb.done.undo'),
)
const practice = ref<TaskInfo | null>(null)
const practiceError = ref('')
let stopTasks: (() => void) | undefined
let stopReceipts: (() => void) | undefined

const step = computed(() => flow.value?.flow.step ?? 'demo')
// The demo comes before the numbered steps.
const number = computed(() => STEPS.indexOf(step.value))
const root = ref<HTMLElement | null>(null)
// Only the words move in: Back, Skip and Next stay under the pointer.
watch(step, () => void nextTick(() => arrive(root.value?.querySelectorAll(':scope > div:not(.nav) > *'))), { flush: 'post' })

// The demo runs only with the brain this app started, which has no key yet.
const demo = ref<ReceiptsModel>(emptyReceipts)
const demoRefused = ref('')
const demoWhy = computed(() => problem(demo.value) ?? demoRefused.value)
const demoState = computed(() => {
  if (demo.value.working === 'demo') return 'running'
  if (demoWhy.value) return 'failed'
  return demo.value.said.length && demo.value.report ? 'done' : 'idle'
})
const demoRuns = computed(() => step.value === 'demo' && demo.value.available && ['idle', 'failed'].includes(demoState.value))
const nextLabel = computed(() => {
  if (step.value === 'done') return t('onb.finish')
  if (step.value === 'demo' && demoState.value === 'running') return t('onb.demo.working')
  if (demoRuns.value) return t(demoState.value === 'failed' ? 'onb.demo.again' : 'onb.demo.run')
  return t('onb.next')
})
async function forward() {
  if (!demoRuns.value) return act('next')
  demoRefused.value = ''
  try {
    await props.api.undoOpen(true)
  } catch (e) {
    demoRefused.value = t(asAppError(e).code === 'busy' ? 'undo.problem.busy' : 'undo.problem.unavailable')
  }
}
function showDemo(m: ReceiptsModel) {
  if (m.rev >= demo.value.rev) demo.value = m
}

async function act(a: 'state' | 'next' | 'back' | 'skip') {
  flow.value = await props.api.onboarding(a)
  if (flow.value.flow.finished) emit('finished')
  if (flow.value.flow.step === 'permissions') await loadPerms()
}
async function loadPerms() {
  perms.value = await props.api.permissionsCheck()
}
async function accepted(v: SettingsView) {
  emit('settings', v)
  await act('state')
}
async function runPractice() {
  practiceError.value = ''
  practice.value = null
  try {
    await props.api.ask('show me a dry run', 'dry-run', null)
  } catch (e) {
    const err = asAppError(e)
    practiceError.value = t('error.' + err.code) + (err.detail ? ` ${err.detail}` : '')
  }
}
const planned = computed(() => practice.value?.lines.filter((l) => / ok=true/.test(l)).length ?? 0)

onMounted(async () => {
  stopTasks = await props.api.onTask((task) => {
    if (step.value === 'practice') practice.value = task
  })
  await act('state')
  stopReceipts = await props.api.onReceipts(showDemo)
  showDemo(await props.api.receiptsModel())
})
onBeforeUnmount(() => {
  stopTasks?.()
  stopReceipts?.()
})
</script>

<template>
  <section v-if="flow" ref="root" class="onboarding" data-testid="onboarding">
    <h1>{{ t('onb.title') }}</h1>
    <p class="muted" data-testid="onb-step">{{ step === 'demo' ? t('onb.demo.first') : format('onb.step', { n: number, total: STEPS.length - 1 }) }}: {{ t('onb.' + step) }}</p>
    <ol class="pills">
      <li v-for="(s, i) in STEPS" :key="s" :class="{ on: s === step, seen: flow.flow.seen.includes(s) }">{{ i || '' }} {{ t('onb.' + s) }}</li>
    </ol>

    <div v-if="step === 'demo'" data-testid="page-demo">
      <h2>{{ t('onb.demo.title') }}</h2>
      <p class="muted">{{ t('onb.demo.sub') }}</p>
      <ol v-if="!demo.said.length" class="demo-lines">
        <li v-for="k in ['make', 'sort', 'undo']" :key="k">{{ t('onb.demo.' + k) }}</li>
      </ol>
      <ul v-else class="demo-lines" aria-live="polite">
        <li v-for="(line, i) in demo.said" :key="i">{{ said(line.text, line.say) }}</li>
      </ul>
      <p v-if="demoState === 'failed'" class="error" role="alert">{{ demoWhy }}</p>
      <p v-else-if="demoState === 'done'">{{ t('onb.demo.done') }}</p>
      <p v-else-if="demoState === 'idle'" class="muted">{{ demo.available ? t('onb.demo.safe') : t('onb.demo.none') }}</p>
    </div>

    <div v-else-if="step === 'agent'" data-testid="page-agent">
      <h2>{{ t('onb.agent.title') }}</h2>
      <p class="muted">{{ t('onb.agent.sub') }}</p>
      <AiModels :api="api" :ai="ai" :brain="brain" />
    </div>

    <ShareView v-else-if="step === 'share'" :api="api" :view="view" :ai="ai" @accepted="accepted" />

    <div v-else-if="step === 'permissions'" data-testid="page-permissions">
      <h2>{{ t('onb.permissions.title') }}</h2>
      <p class="muted">{{ t('onb.permissions.sub') }}</p>
      <ul class="perms">
        <li v-for="r in perms" :key="r.id" :class="'perm-' + r.state" :data-perm="r.id">
          <strong>{{ t('perm.' + r.id + '.title') }}</strong>
          <span>{{ t('perm.' + r.id + '.' + r.state) }}</span>
        </li>
      </ul>
      <button type="button" @click="loadPerms">{{ t('recheck') }}</button>
    </div>

    <div v-else-if="step === 'voice'" data-testid="page-voice">
      <h2>{{ t('onb.voice.title') }}</h2>
      <p class="muted">{{ t('onb.voice.sub') }}</p>
      <p>
        {{ view.hotkey.state === 'failed' ? format('talk.failed', { detail: view.hotkey.detail }) : format('talk.hint.global', { key: view.talk_display }) }}
      </p>
      <p class="muted">{{ voiceStays(view.voice_local, ai) ? t('stt.local.note') : t('stt.cloud.note') }}</p>
    </div>

    <div v-else-if="step === 'practice'" data-testid="page-practice">
      <h2>{{ t('onb.practice.title') }}</h2>
      <p class="muted">{{ t('onb.practice.sub') }}</p>
      <button type="button" data-testid="practice-run" :disabled="!flow.may_send || practice?.state === 'running'" @click="runPractice">
        {{ practice ? t('onb.practice.again') : t('onb.practice.run') }}
      </button>
      <p v-if="practice?.state === 'running'">{{ t('onb.practice.running') }}</p>
      <p v-else-if="practice?.state === 'done'" data-testid="practice-result">{{ format('onb.practice.result', { n: planned }) }}</p>
      <p v-else-if="practice?.state === 'failed' || practiceError" class="error">{{ t('onb.practice.failed') }} <small>{{ practice?.error ?? practiceError }}</small></p>
    </div>

    <div v-else data-testid="page-done">
      <h2>{{ t('onb.done.title') }}</h2>
      <p>{{ t('onb.done.sub') }}</p>
      <p data-testid="onb-undo">{{ undoLine }}</p>
    </div>

    <p v-if="step === 'share' && !flow.can_continue" class="muted">{{ t('onb.locked') }}</p>
    <div class="nav">
      <button v-if="flow.can_back" type="button" data-action="back" @click="act('back')">{{ t('onb.back') }}</button>
      <button v-if="flow.can_skip" type="button" data-action="skip" @click="act('skip')">{{ t('onb.skip') }}</button>
      <button type="button" data-action="next" :disabled="!flow.can_continue || (step === 'demo' && demoState === 'running')" @click="forward">
        {{ nextLabel }}
      </button>
    </div>
  </section>
</template>
