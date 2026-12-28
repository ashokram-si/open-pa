<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import icon from '../assets/icon.png'
import { moves } from './motion'
import type { Mood, Orb } from './orb'

// The logo, alive. The picture shows first and stays where there is no WebGL,
// so the bar never waits for the 3D part.
const props = withDefaults(defineProps<{ mood: Mood; level?: number; size?: number }>(), { level: 0, size: 44 })
const canvas = ref<HTMLCanvasElement | null>(null)
const ready = ref(false)
let orb: Orb | null = null
let gone = false

function look(e: PointerEvent) {
  const b = canvas.value?.getBoundingClientRect()
  if (b) orb?.look(Math.max(-1, Math.min(1, (e.clientX - b.left - b.width / 2) / 200)), Math.max(-1, Math.min(1, (e.clientY - b.top - b.height / 2) / 120)))
}
onMounted(async () => {
  if (typeof WebGLRenderingContext === 'undefined') return
  const { makeOrb } = await import('./orb').catch(() => ({ makeOrb: null }))
  if (gone || !canvas.value || !makeOrb) return
  orb = makeOrb(canvas.value, props.size, !moves())
  if (!orb) return
  ready.value = true
  orb.mood(props.mood)
  window.addEventListener('pointermove', look)
})
watch(() => props.mood, (m) => orb?.mood(m))
watch(() => props.level, (v) => orb?.level(v))
onBeforeUnmount(() => {
  gone = true
  window.removeEventListener('pointermove', look)
  orb?.stop()
})
</script>

<template>
  <span class="orb3d" :data-mood="mood" aria-hidden="true">
    <img v-if="!ready" class="logo" :src="icon" alt="" />
    <canvas ref="canvas" :width="size" :height="size" :class="{ off: !ready }" />
  </span>
</template>
