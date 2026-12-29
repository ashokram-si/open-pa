<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api as realApi, type Api } from '../api'
import { format, saidAll, t } from '../i18n'
import { useFit } from '../undo/useFit'
import { useOverlayModel } from './useModel'

// The confirm pill, or the approval card when the brain names the exact
// action. Cancel denies, Now approves, Esc cancels. Running out of time is a
// denial (the session denies it too): the pill never approves itself.
const props = withDefaults(defineProps<{ api?: Api; tickMs?: number }>(), { api: () => realApi, tickMs: 250 })
/** A yes counts only after this long (the shell checks it too): a click meant
 *  for the app under the card must not approve anything. */
const SETTLE_MS = 1000
const model = useOverlayModel(props.api)
const root = useFit(props.api)
const confirm = computed(() => model.value.confirm)
const left = ref(0)
const armed = ref(false)
let timer: ReturnType<typeof setInterval> | undefined
let deadline = 0

watch(
  () => confirm.value?.confirm_id,
  (id) => {
    clearInterval(timer)
    armed.value = false
    if (!id || !confirm.value) return
    window.scrollTo?.(0, 0) // a new question starts at its top
    const shown = Date.now()
    deadline = shown + confirm.value.countdown_s * 1000
    const tick = () => {
      left.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
      armed.value = Date.now() - shown >= SETTLE_MS
    }
    tick()
    timer = setInterval(tick, props.tickMs)
  },
  { immediate: true },
)

const expired = computed(() => confirm.value !== null && left.value <= 0)
// The first-frame consent of a real run (who receives the screen) uses the same pill.
const isConsent = computed(() => confirm.value?.confirm_id === 'consent')
const final = computed(() => confirm.value?.exact?.class === 'not_undoable')
/** Every detail on a card; a plain question without any stays a pill. */
const card = computed(() => {
  const e = confirm.value?.exact
  return e && (final.value || e.target || e.content) ? { ...e, action: saidAll(e.action, e.parts) || confirm.value!.summary } : null
})
// Long text scrolls, so all of it can be read; nothing is cut away.
const scrolls = (text: string) => text.length > 220 || text.split('\n').length > 5
const rows = computed(() =>
  card.value
    ? [
        [t('approve.action'), card.value.action],
        [t('approve.where'), card.value.target],
        [t('approve.text'), card.value.content],
      ].filter((r) => r[1])
    : [],
)

function answer(approved: boolean, key: boolean) {
  const c = confirm.value
  if (c && !expired.value && (armed.value || !approved)) void props.api.confirmAnswer(c.confirm_id, approved, key)
}
/** Enter, Space or a screen reader press a button without a pointer (detail 0). */
const click = (approved: boolean, e: MouseEvent) => answer(approved, e.detail === 0)
function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') answer(false, true)
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  clearInterval(timer)
})
</script>

<template>
  <div ref="root" class="pill-room">
    <div v-if="confirm && card" class="paper" role="alertdialog" aria-labelledby="pill-title" aria-describedby="pill-what pill-time" data-testid="approval">
      <div>
        <h1 id="pill-title"><mark v-if="final">{{ t('approve.final') }}</mark><template v-else>{{ t('approve.ok') }}</template></h1>
        <dl id="pill-what">
          <template v-for="[name, text] in rows" :key="name">
            <dt>{{ name }}</dt>
            <dd><div class="exact" :class="{ scrolls: scrolls(text!), typed: name === t('approve.text') }" :tabindex="scrolls(text!) ? 0 : undefined">{{ text }}</div></dd>
          </template>
        </dl>
        <hr />
        <div class="row">
          <span id="pill-time" class="soft grow">{{ expired ? t('pill.expired') : format('approve.countdown', { s: left }) }}</span>
          <button type="button" data-action="cancel" @click="click(false, $event)">{{ t('pill.cancel') }}</button>
          <button type="button" class="mark" data-action="now" :disabled="expired" :aria-disabled="!armed" @click="click(true, $event)">{{ t('approve.do') }}</button>
        </div>
      </div>
    </div>
    <div v-else-if="confirm" class="pill" role="alertdialog" aria-labelledby="pill-title" aria-describedby="pill-what" data-testid="pill">
      <h2 id="pill-title">{{ isConsent ? t('pill.consent.title') : t('pill.title') }}</h2>
      <p id="pill-what" class="summary">{{ saidAll(confirm.summary, confirm.exact?.parts) }}</p>
      <p class="muted">
        {{ expired ? t('pill.expired') : format('pill.countdown', { s: left }) }} <small>{{ t('pill.esc') }}</small>
      </p>
      <div class="buttons">
        <button type="button" data-action="cancel" @click="click(false, $event)">{{ t('pill.cancel') }}</button>
        <button type="button" data-action="now" :disabled="expired" :aria-disabled="!armed" @click="click(true, $event)">{{ isConsent ? t('pill.accept') : t('pill.now') }}</button>
      </div>
    </div>
  </div>
</template>
