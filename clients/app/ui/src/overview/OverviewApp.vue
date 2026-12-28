<script setup lang="ts">
import { gsap } from 'gsap'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { format, lang, t } from '../i18n'
import { moves } from '../motion/motion'
import { dollars } from '../undo/words'
import DotNumber from './DotNumber.vue'
import type { Roll } from './roll'
import type { Overview } from './types'

const props = defineProps<{ data: Overview }>()
const canvas = ref<HTMLCanvasElement | null>(null)
const root = ref<HTMLElement | null>(null)
const flat = ref(false)
const over = ref<number | null>(null)
const day = ref<number | null>(null)
let roll: Roll | null = null
let gone = false

const most = computed(() => Math.max(1, ...props.data.days.map((d) => d.made)))
const mostHour = computed(() => Math.max(1, ...props.data.hours))
const mostApp = computed(() => Math.max(1, ...props.data.apps.map((a) => a.made)))
const date = (s: number, long = false) => new Date(s * 1000).toLocaleDateString(lang.value, long ? { weekday: 'long', day: 'numeric', month: 'long' } : { day: 'numeric', month: 'short' })
const span = computed(() => `${date(props.data.days[0]!.start)} – ${date(props.data.now)}`)
const sent = computed(() => ['requests', 'screenshots', 'recordings', 'live sessions'].filter((k) => k === 'requests' || k === 'screenshots' || props.data.sent[k]).map((k) => ({ k, n: props.data.sent[k] ?? 0 })))
const picked = computed(() => (day.value === null ? null : props.data.days[day.value]!))
const dayLine = computed(() => (picked.value ? format('over.day', { day: date(picked.value.start, true), made: picked.value.made, undone: picked.value.undone }) : t('over.days.hint')))
const line = computed(() => (over.value === null ? null : props.data.tape[over.value]))
const caption = computed(() => line.value ? `${new Date(line.value.at * 1000).toLocaleString(lang.value, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}  ${line.value.text}${line.value.can_undo ? `, ${t('over.tape.back')}` : ''}` : props.data.tape.length ? t('over.drag') : '')
const HOUR = 6
const dots = (n: number) => Math.ceil((n / mostHour.value) * HOUR)

const words = () => ({ head: 'OPEN PA', span: span.value, undone: t('over.tape.undone'), empty: t('over.empty') })
const print = () => roll?.print(props.data.tape, words(), lang.value)
watch(() => props.data, () => void nextTick(print))

onMounted(async () => {
  if (moves()) {
    gsap.from(root.value!.querySelectorAll('.made'), { attr: { height: 0, y: 60 }, duration: 0.7, ease: 'power4.out', stagger: 0.018 })
    gsap.from(root.value!.querySelectorAll('.app-bar'), { scaleX: 0, transformOrigin: '0 50%', duration: 0.7, ease: 'power4.out', stagger: 0.07, clearProps: 'all' })
  }
  const { makeRoll } = await import('./roll').catch(() => ({ makeRoll: null }))
  if (gone || !canvas.value) return
  roll = makeRoll ? makeRoll(canvas.value, !moves(), (n) => (over.value = n)) : null
  flat.value = !roll
  print()
})
onBeforeUnmount(() => {
  gone = true
  roll?.dispose()
})
</script>

<template>
  <main ref="root" class="ov">
    <header>
      <h1>Open PA</h1>
      <p>{{ span }}</p>
      <p class="ov-here">{{ t('over.here') }}</p>
    </header>

    <section class="ov-left" :aria-label="t('over.changes')">
      <DotNumber class="big" :value="data.made" :label="t('over.made')" />
      <div class="ov-trio">
        <DotNumber class="undone" :value="data.undone" :label="t('over.undone')" />
        <DotNumber :value="data.can_undo" :label="t('over.can_undo')" />
        <DotNumber :value="data.approved" :label="t('over.approved')" />
      </div>
      <h2>{{ t('over.days') }}</h2>
      <!-- Made goes up from the line, what was undone goes down from it. -->
      <div class="ov-days" @pointerleave="day = null">
        <button v-for="(d, i) in data.days" :key="d.start" type="button" :class="{ on: day === i }"
          :aria-label="format('over.day', { day: date(d.start, true), made: d.made, undone: d.undone })" @pointerenter="day = i" @focus="day = i" @blur="day = null">
          <svg viewBox="0 0 10 100" preserveAspectRatio="none" aria-hidden="true">
            <rect class="made" x="1.5" width="7" :y="60 - (56 * d.made) / most" :height="(56 * d.made) / most" />
            <rect class="line" x="0" width="10" y="60" height="1.6" />
            <rect class="gone" x="1.5" width="7" y="61.6" :height="(56 * d.undone) / most" />
          </svg>
        </button>
      </div>
      <p class="ov-note" aria-live="polite">{{ dayLine }}</p>
    </section>

    <figure class="ov-roll">
      <canvas v-show="!flat" ref="canvas" tabindex="0" role="img" :aria-label="t('over.tape')" @keydown.down.prevent="roll?.wind(1)" @keydown.up.prevent="roll?.wind(-1)" />
      <ol :class="flat ? 'ov-flat' : 'sr'">
        <li v-for="(l, i) in data.tape" :key="i" :class="{ gone: l.state === 'undone' }">{{ l.text }}<template v-if="l.state === 'undone'">{{ `, ${t('over.undone')}` }}</template></li>
        <li v-if="!data.tape.length">{{ t('over.empty') }}</li>
      </ol>
      <figcaption aria-hidden="true">{{ caption }}</figcaption>
    </figure>

    <section class="ov-right" :aria-label="t('over.sent')">
      <DotNumber class="big" :value="data.local_tasks" :label="format('over.local', { n: data.tasks })" />
      <h2>{{ t('over.sent') }}</h2>
      <dl class="ov-sent">
        <div v-for="s in sent" :key="s.k"><dt>{{ t('over.sent.' + s.k) }}</dt><dd>{{ s.n.toLocaleString(lang) }}</dd></div>
        <div v-if="data.cost.reported"><dt>{{ t('over.cost') }}</dt><dd>{{ data.cost.usd ? dollars(data.cost.usd) : '$0' }}</dd></div>
        <div v-if="data.cost.unknown"><dt>{{ t('over.cost.unknown') }}</dt><dd>{{ data.cost.unknown }}</dd></div>
        <div v-if="data.uncounted"><dt>{{ t('over.uncounted') }}</dt><dd>{{ data.uncounted }}</dd></div>
      </dl>
      <h2>{{ t('over.apps') }}</h2>
      <ol class="ov-apps">
        <li v-for="a in data.apps" :key="a.name">
          <span class="app-name">{{ a.name }}</span>
          <svg class="app-bar" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect :width="(100 * a.made) / mostApp" height="10" /></svg>
          <span class="app-n">{{ a.made }}</span>
        </li>
        <li v-if="!data.apps.length" class="ov-note">{{ t('over.none') }}</li>
      </ol>
      <h2>{{ t('over.hours') }}</h2>
      <svg class="ov-hours" viewBox="0 0 240 72" role="img" :aria-label="format('over.busiest', { h: String(data.hours.indexOf(Math.max(...data.hours))).padStart(2, '0') })">
        <template v-for="(n, h) in data.hours" :key="h">
          <circle v-for="k in HOUR" :key="k" :cx="h * 10 + 5" :cy="65 - k * 9.4" :r="k <= dots(n) ? 3.7 : 0.9" />
        </template>
        <text v-for="h in [0, 6, 12, 18]" :key="h" :x="h * 10 + 1" y="71">{{ String(h).padStart(2, '0') }}</text>
      </svg>
    </section>
  </main>
</template>

<style>
body:has(.ov) { margin: 0; background: #ffd02e; }
.ov { --ground: #ffd02e; --ink: #17150f; --red: #b80f1c; --faint: rgb(23 21 15 / 0.2); box-sizing: border-box; min-height: 100vh; padding: 26px 34px 24px; display: grid;
  grid-template: auto 1fr / minmax(250px, 1fr) minmax(320px, 1.25fr) minmax(250px, 1fr); column-gap: 34px; background: var(--ground); color: var(--ink);
  font: 500 13px/1.35 ui-monospace, "SF Mono", Consolas, monospace; user-select: none; }
.ov p, .ov h1, .ov h2, .ov dl, .ov dd, .ov ol, .ov figure { margin: 0; padding: 0; }
.ov header { grid-column: 1 / -1; display: flex; align-items: baseline; gap: 22px; padding-bottom: 20px; }
.ov h1 { font: 800 21px/1 ui-monospace, "SF Mono", Consolas, monospace; letter-spacing: -0.03em; }
.ov-here { margin-left: auto !important; }
.ov h2 { font: 700 13px/1 ui-monospace, "SF Mono", Consolas, monospace; margin: 26px 0 0; padding-bottom: 9px;
  background: radial-gradient(circle, var(--ink) 1.1px, transparent 1.3px) 0 100% / 6px 4px repeat-x; }
.ov section { display: flex; flex-direction: column; }
.dots { display: flex; flex-direction: column; gap: 9px; }
.dots svg { display: block; fill: var(--ink); height: 38px; max-width: 100%; align-self: flex-start; overflow: visible; }
.dots.big svg { height: 104px; }
.dots.undone { color: var(--red); }
.dots.undone svg { fill: var(--red); }
.dots.big .dots-label { font-weight: 700; font-size: 15px; }
.ov-trio { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-top: 28px; align-items: start; }
.ov-days { display: flex; flex: 1; min-height: 150px; max-height: 330px; margin-top: 12px; }
.ov-days button { flex: 1; min-width: 0; min-height: 0; padding: 0; border: 0; border-radius: 0; background: none; cursor: default; color: inherit; }
.ov-days svg { display: block; width: 100%; height: 100%; fill: var(--ink); overflow: visible; }
.ov-days .gone { fill: var(--red); }
.ov-days:hover button:not(.on) .made, .ov-days:hover button:not(.on) .gone { opacity: 0.35; }
.ov-days button:focus-visible { outline: 2px solid var(--ink); }
.ov-note { min-height: 36px; padding-top: 6px !important; }
.ov-roll { position: relative; min-height: 560px; display: flex; flex-direction: column; }
.ov-roll canvas { position: absolute; inset: -34px -90px 26px; width: calc(100% + 180px); height: calc(100% + 8px); cursor: grab; touch-action: none; outline: 0; }
.ov-roll canvas:active { cursor: grabbing; }
.ov-roll canvas:focus-visible + ol + figcaption { outline: 2px solid var(--ink); outline-offset: 4px; }
.ov-roll figcaption { margin-top: auto; text-align: center; min-height: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; position: relative; pointer-events: none; }
.ov-flat { background: #fffdf6; color: #17150f; padding: 18px 18px 18px 36px !important; overflow: auto; max-height: 520px; }
.ov-flat .gone { color: #b80f1c; text-decoration: line-through; }
.ov-sent { display: flex; flex-direction: column; gap: 5px; padding-top: 10px !important; }
.ov-sent div { display: flex; justify-content: space-between; gap: 12px; }
.ov-sent dd { font-weight: 700; }
.ov-apps { list-style: none; display: flex; flex-direction: column; gap: 6px; padding-top: 11px !important; }
.ov-apps li:not(.ov-note) { display: grid; grid-template-columns: 8.6em 1fr 2.4em; align-items: center; gap: 10px; }
.app-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.app-bar { width: 100%; height: 15px; fill: var(--ink); }
.app-n { text-align: right; font-weight: 700; }
.ov-hours { width: 100%; margin-top: 8px; fill: var(--ink); overflow: visible; }
.ov-hours text { font: 500 7px ui-monospace, "SF Mono", Consolas, monospace; }
.ov-wait { place-content: center; }
.ov-wait button { font: inherit; font-weight: 700; color: inherit; background: none; border: 0; text-decoration: underline; cursor: pointer; }
.mac .ov { padding-top: 46px; }
@media (max-width: 940px) { .ov { grid-template-columns: 1fr 1fr; } .ov-roll { grid-column: 1 / -1; grid-row: 2; height: 560px; } }
@media (prefers-color-scheme: dark) { body:has(.ov) { background: #17150f; } .ov { --ground: #17150f; --ink: #ffd02e; --red: #ff6257; --faint: rgb(255 208 46 / 0.25); } }
</style>
