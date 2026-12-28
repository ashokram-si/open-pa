<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { asAppError, type Api } from '../api'
import { filterEntries, groupEntries } from '../history'
import { t } from '../i18n'
import { arrive } from '../motion/motion'
import type { HistoryEntry } from '../types'
import WeekView from './WeekView.vue'

// Tasks of past runs with what happened. Kept on this computer only.
const props = defineProps<{ api: Pick<Api, 'historyList' | 'historyClear' | 'undoOpen'> }>()
const emit = defineEmits<{ again: [HistoryEntry] }>()
const entries = ref<HistoryEntry[]>([])
const query = ref('')
const selected = ref<string | null>(null)
const refused = ref<string | null>(null)
/** Midnight of the one day to show; null: all of them. */
const day = ref<number | null>(null)
const root = ref<HTMLElement | null>(null)

const onDay = computed(() => (day.value === null ? entries.value : entries.value.filter((e) => new Date(e.started_ms).setHours(0, 0, 0, 0) === day.value)))
const groups = computed(() => groupEntries(filterEntries(onDay.value, query.value)))
const detail = computed(() => entries.value.find((e) => e.uid === selected.value) ?? null)

const land = () => void nextTick(() => arrive(root.value?.querySelectorAll('.group .row')))
watch(day, land)

async function load() {
  entries.value = await props.api.historyList()
  land()
}
async function clear() {
  await props.api.historyClear()
  selected.value = day.value = null
  await load()
}
/** The receipt, or the demo of undo: no AI, no account, only sample files. */
async function openReceipt(demo: boolean) {
  refused.value = null
  try {
    await props.api.undoOpen(demo)
  } catch (e) {
    const code = asAppError(e).code
    refused.value = t(code === 'busy' ? 'undo.problem.busy' : code === 'no_receipt' ? 'receipt.none' : 'undo.problem.unavailable')
  }
}
onMounted(load)
</script>

<template>
  <section ref="root" class="history" data-testid="history">
    <h2>{{ t('history.title') }}</h2>
    <div class="row2">
      <button type="button" data-testid="undo-show" @click="openReceipt(false)">{{ t('undo.menu.show') }}</button>
      <button type="button" data-testid="undo-demo" @click="openReceipt(true)">{{ t('undo.menu.demo') }}</button>
    </div>
    <p v-if="refused" class="error" role="alert">{{ refused }}</p>
    <WeekView v-if="entries.length" :entries="entries" :day="day" @day="day = $event" />
    <input v-model="query" type="search" :placeholder="t('history.search')" :aria-label="t('history.search')" />
    <p v-if="!entries.length" class="muted">{{ t('history.empty') }}</p>
    <div v-for="[group, list] in groups" :key="group" class="group">
      <h3>{{ t('history.' + group) }}</h3>
      <ul>
        <li v-for="e in list" :key="e.uid">
          <button type="button" class="row" :class="{ on: e.uid === selected }" :data-uid="e.uid" @click="selected = e.uid">
            <span>{{ e.text || t('history.voice') }}</span>
            <span :class="'state-' + e.state">{{ t('tasks.state.' + e.state) }}</span>
          </button>
        </li>
      </ul>
    </div>
    <div v-if="detail" class="detail" data-testid="history-detail">
      <h3>{{ detail.text || t('history.voice') }}</h3>
      <p class="muted">
        {{ t('history.mode') }}: {{ t('mode.' + detail.mode) }}<template v-if="detail.app">, {{ t('history.app') }}: {{ detail.app }}</template>
      </p>
      <p v-if="detail.error" class="error"><small>{{ detail.error }}</small></p>
      <h4>{{ t('history.detail') }}</h4>
      <pre v-if="detail.lines.length">{{ detail.lines.join('\n') }}</pre>
      <p v-else class="muted">{{ t('history.none_lines') }}</p>
      <button v-if="detail.text && !detail.text.includes('[hidden]')" type="button" @click="emit('again', detail)">{{ t('history.again') }}</button>
    </div>
    <p v-else-if="entries.length" class="muted">{{ t('history.pick') }}</p>
    <button v-if="entries.length" type="button" class="danger" data-testid="history-clear" @click="clear">{{ t('history.clear') }}</button>
  </section>
</template>
