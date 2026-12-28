<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { week, type Day } from '../history'
import { format, lang, t } from '../i18n'
import { count, grow } from '../motion/motion'
import type { HistoryEntry } from '../types'

// The last seven days at a glance. A day is a button: it shows only that day.
const props = defineProps<{ entries: HistoryEntry[]; day: number | null }>()
const emit = defineEmits<{ day: [number | null] }>()
const days = computed(() => week(props.entries))
const most = computed(() => Math.max(1, ...days.value.map((d) => d.total)))
const sum = computed(() => ({
  total: days.value.reduce((n, d) => n + d.total, 0),
  done: days.value.reduce((n, d) => n + d.done, 0),
  failed: days.value.reduce((n, d) => n + d.failed, 0),
  other: days.value.reduce((n, d) => n + d.other, 0),
}))
const shown = ref({ total: 0, done: 0, failed: 0, other: 0 })
const root = ref<HTMLElement | null>(null)
let stops: Array<() => void> = []

const name = (d: Day, weekday: 'short' | 'long') => new Date(d.start).toLocaleDateString(lang.value, { weekday })
const says = (d: Day) => format('week.day', { day: name(d, 'long'), total: d.total, done: d.done, failed: d.failed, other: d.other })

function run() {
  stops.forEach((f) => f())
  stops = (['total', 'done', 'failed', 'other'] as const).map((k) => count(sum.value[k], (n) => (shown.value[k] = n)))
}
watch(sum, run, { immediate: true })
onMounted(() => void nextTick(() => grow(root.value?.querySelectorAll('.week-bar'))))
onBeforeUnmount(() => stops.forEach((f) => f()))
</script>

<template>
  <div ref="root" class="week" role="group" :aria-label="t('week.title')" data-testid="week">
    <dl class="week-sum">
      <div><dt>{{ t('week.tasks') }}</dt><dd data-testid="week-total">{{ shown.total }}</dd></div>
      <div><dt>{{ t('week.done') }}</dt><dd class="is-done">{{ shown.done }}</dd></div>
      <div><dt>{{ t('week.failed') }}</dt><dd class="is-failed">{{ shown.failed }}</dd></div>
      <div v-if="sum.other"><dt>{{ t('week.other') }}</dt><dd class="is-other">{{ shown.other }}</dd></div>
    </dl>
    <div class="week-days">
      <button v-for="d in days" :key="d.start" type="button" class="week-day" :aria-pressed="day === d.start" :aria-label="says(d)" :title="says(d)"
        :disabled="!d.total" @click="emit('day', day === d.start ? null : d.start)">
        <svg class="week-plot" viewBox="0 0 10 64" preserveAspectRatio="none" aria-hidden="true">
          <g class="week-bar">
            <rect class="is-done" x="0" width="10" :y="64 - (60 * d.done) / most" :height="(60 * d.done) / most" />
            <rect class="is-failed" x="0" width="10" :y="64 - (60 * (d.done + d.failed)) / most" :height="(60 * d.failed) / most" />
            <rect class="is-other" x="0" width="10" :y="64 - (60 * d.total) / most" :height="(60 * d.other) / most" />
            <rect v-if="!d.total" class="is-none" x="0" width="10" y="62" height="2" />
          </g>
        </svg>
        <span aria-hidden="true">{{ name(d, 'short') }}</span>
      </button>
    </div>
  </div>
</template>
