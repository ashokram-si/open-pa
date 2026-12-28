<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api as realApi, asAppError, type Api } from '../api'
import { format, lang, langFromLocale, setLang, t } from '../i18n'
import { emptyReceipts, type ReceiptAction, type ReceiptsModel } from '../types'
import ReceiptLines from './ReceiptLines.vue'
import SaveReceipt from './SaveReceipt.vue'
import UndoResult from './UndoResult.vue'
import { useFit } from './useFit'
import { age, ai, announce, askKey, askTitle, changes, cost, ending, hint, isStamped, maybe, sent, staying } from './words'

// The paper receipt: what changed, what can be undone, and the buttons. First
// any task that was cut off, then the newest task.
const props = withDefaults(defineProps<{ api?: Api }>(), { api: () => realApi })
const model = ref<ReceiptsModel>({ ...emptyReceipts })
const said = ref('')
const refused = ref<string | null>(null)
const root = useFit(props.api)
let stop: (() => void) | undefined

const cut = computed(() => model.value.interrupted[0] ?? null)
const receipt = computed(() => model.value.receipt)
/** The undo shortcut asks about this receipt. */
const asks = computed(() => model.value.asking === 'shown' && !!receipt.value && !cut.value && !model.value.working)
let tabbed = false
const canUndo = computed(() => model.value.available && !model.value.working && (receipt.value?.can_undo ?? 0) > 0)
const blocked = computed(() => (model.value.blocked ? t('undo.blocked.' + model.value.blocked) : null))
const when = computed(() =>
  new Intl.DateTimeFormat(lang.value, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(
    new Date((receipt.value?.started ?? 0) * 1000),
  ),
)

function update(m: ReceiptsModel) {
  if (m.rev < model.value.rev) return
  if (m.asking === 'shown' && model.value.asking !== 'shown') {
    // No button has the keyboard until Tab: a stray Enter or Space must not press one.
    tabbed = false
    ;(document.activeElement as HTMLElement | null)?.blur?.()
  }
  model.value = m
  refused.value = null
  const now = announce(m)
  if (now !== said.value) said.value = now
}
async function act(action: ReceiptAction) {
  try {
    await props.api.receiptAction(action)
  } catch (e) {
    if (action === 'asked' && asAppError(e).code === 'generic') return // too soon, or over: the card stays as it is
    refused.value = t(asAppError(e).code === 'busy' ? 'undo.problem.busy' : 'undo.problem.unavailable')
  }
}
function onKey(e: KeyboardEvent) {
  if (asks.value) {
    const what = askKey(e, tabbed)
    if (what === 'pass') {
      tabbed = true
      return
    }
    e.preventDefault()
    if (what === 'undo') void act('asked')
    if (what === 'close') void act('close')
    return
  }
  if (e.key === 'Escape' && !model.value.working) void act('close')
}
onMounted(async () => {
  window.addEventListener('keydown', onKey)
  stop = await props.api.onReceipts(update)
  const boot = await props.api.boot(navigator.language)
  setLang(boot.lang ?? langFromLocale(navigator.language))
  update(await props.api.receiptsModel())
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  stop?.()
})
</script>

<template>
  <div ref="root" class="paper-room">
    <p class="sr" role="status" aria-live="polite">{{ said }}</p>
    <section v-if="cut" class="paper" aria-labelledby="card-title" data-testid="interrupted">
      <div>
        <h1 id="card-title"><mark>{{ t('undo.cut.title') }}</mark></h1>
        <p class="strong">{{ cut.request }}</p>
        <hr />
        <ReceiptLines :key="cut.task" :lines="cut.lines" />
        <hr />
        <UndoResult :model="model" />
        <p v-if="refused" class="strong bad" role="alert">{{ refused }}</p>
        <div v-if="model.working" class="row">
          <span class="spin" aria-hidden="true"></span>
          <span class="strong grow">{{ t('undo.working.' + model.working) }}</span>
          <button type="button" data-action="stop" @click="act('stop')">{{ t('undo.stop') }}</button>
        </div>
        <template v-else>
          <p id="cut-ask" class="soft">{{ t('undo.cut.ask') }}</p>
          <div class="row" role="group" aria-labelledby="cut-ask">
            <button type="button" class="mark" data-action="interrupted" :disabled="!model.available || cut.can_undo === 0" @click="act('interrupted')">
              {{ t('undo.cut.undo') }}
            </button>
            <button type="button" data-action="keep" :disabled="!model.available" @click="act('keep')">{{ t('undo.cut.keep') }}</button>
            <span class="grow"></span>
            <span v-if="model.interrupted.length > 1" class="soft">{{ format('undo.cut.more', { n: model.interrupted.length - 1 }) }}</span>
          </div>
          <template v-if="cut.again">
            <hr />
            <p v-if="maybe(cut)" id="cut-maybe" class="strong" data-testid="maybe">{{ maybe(cut) }}</p>
            <p id="cut-again" class="soft">{{ t('undo.again.hint') }}</p>
            <div class="row">
              <button type="button" data-action="again" :disabled="!model.available" :aria-describedby="maybe(cut) ? 'cut-maybe cut-again' : 'cut-again'" @click="act('again')">{{ t('undo.again') }}</button>
            </div>
          </template>
        </template>
      </div>
    </section>

    <section v-else class="paper" aria-labelledby="card-title" data-testid="receipt">
      <div>
        <header>
          <h1 id="card-title" class="printed">{{ t('receipt.title') }}</h1>
          <time v-if="receipt" class="soft">{{ when }}</time>
          <button type="button" class="close" :aria-label="t('receipt.close')" data-action="close" @click="act('close')">
            <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" /></svg>
          </button>
        </header>
        <template v-if="asks">
          <h2 data-testid="asks"><mark>{{ askTitle(receipt!) }}</mark></h2>
          <p class="soft">{{ age(receipt!.started) }}</p>
        </template>
        <template v-if="receipt">
          <p class="strong">{{ receipt.request }}</p>
          <p v-if="ending(receipt)" class="soft">{{ ending(receipt) }}</p>
          <hr />
          <ReceiptLines :key="receipt.task" :lines="receipt.lines" />
          <hr />
          <dl>
            <dt>{{ t('receipt.ai') }}</dt>
            <dd>{{ ai(receipt) }}</dd>
            <dt>{{ t('receipt.sent') }}</dt>
            <dd>{{ sent(receipt) }}</dd>
            <template v-if="cost(receipt)">
              <dt>{{ t('receipt.cost') }}</dt>
              <dd>{{ cost(receipt) }}</dd>
            </template>
          </dl>
        </template>
        <UndoResult :model="model" />
        <p v-if="refused" class="strong bad" role="alert">{{ refused }}</p>
        <div v-if="model.working" class="row">
          <span class="spin" aria-hidden="true"></span>
          <span class="strong grow">{{ t('undo.working.' + model.working) }}</span>
          <button type="button" data-action="stop" @click="act('stop')">{{ t('undo.stop') }}</button>
        </div>
        <template v-else-if="asks">
          <p v-if="staying(receipt!)" class="soft">{{ staying(receipt!) }}</p>
          <div class="row">
            <button v-if="canUndo" type="button" class="mark" data-action="asked" @click="act('asked')">
              {{ format('undo.ask.yes', { changes: changes(receipt!.can_undo) }) }}
            </button>
            <button type="button" data-action="keep-it" @click="act('close')">{{ t(canUndo ? 'undo.ask.keep' : 'undo.ask.close') }}</button>
          </div>
          <p v-if="canUndo" class="soft" aria-hidden="true">{{ t('undo.ask.keys') }}</p>
        </template>
        <template v-else-if="receipt && receipt.can_undo > 0">
          <div class="row">
            <button type="button" :class="{ mark: !blocked }" data-action="last" :disabled="!canUndo || !!blocked"
              :aria-describedby="blocked ? 'blocked' : undefined" @click="act('last')">{{ t('undo.last') }}</button>
            <button type="button" :class="{ mark: !!blocked }" data-action="all" :disabled="!canUndo" @click="act('all')">{{ t('undo.all') }}</button>
          </div>
          <p v-if="blocked" id="blocked" class="soft">{{ blocked }}</p>
          <p class="soft">{{ hint(model.keys) }}</p>
        </template>
        <!-- Its own row: it never covers words. Every line says it already. -->
        <p v-else-if="receipt && isStamped(receipt)" class="stamp" aria-hidden="true"><span>{{ t('receipt.stamp') }}</span></p>
        <SaveReceipt v-if="receipt?.file && !model.working" :key="receipt.task" :api="props.api" :file="receipt.file" />
      </div>
    </section>
  </div>
</template>
