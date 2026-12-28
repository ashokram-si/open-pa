<script setup lang="ts">
import { gsap } from 'gsap'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { moves } from '../motion/motion'

// A number as a receipt printer makes it: 5 by 7 dots. A changed digit swaps
// only the dots that differ.
const props = defineProps<{ value: number; label: string }>()
const FONT: Record<string, string> = {
  0: '01110100011001110101110011000101110', 1: '00100011000010000100001000010001110', 2: '01110100010000100010001000100011111',
  3: '11111000100010000010000011000101110', 4: '00010001100101010010111110001000010', 5: '11111100001111000001000011000101110',
  6: '00110010001000011110100011000101110', 7: '11111000010001000100010000100001000', 8: '01110100011000101110100011000101110',
  9: '01110100011000101111000010001001100',
}
const text = computed(() => String(Math.max(0, Math.round(props.value))))
const cells = computed(() => [...text.value].flatMap((c, d) => [...FONT[c]!].map((on, i) => ({ key: `${text.value.length - d}-${i}`, x: d * 6 + (i % 5), y: Math.floor(i / 5), on: on === '1' }))))
const width = computed(() => text.value.length * 6 - 1)
const root = ref<SVGSVGElement | null>(null)
const ON = 0.47
const OFF = 0.09

function set(first: boolean) {
  const dots = root.value?.querySelectorAll('circle')
  if (!dots) return
  const r = (i: number) => (cells.value[i]!.on ? ON : OFF)
  if (!moves()) return void gsap.set(dots, { attr: { r } })
  if (first) gsap.set(dots, { attr: { r: OFF } })
  gsap.to(dots, { attr: { r }, duration: 0.28, ease: 'back.out(2.5)', overwrite: true, stagger: first ? (i: number) => cells.value[i]!.y * 0.05 + cells.value[i]!.x * 0.012 : 0 })
}
onMounted(() => set(true))
watch(text, () => void nextTick(() => set(false)))
onBeforeUnmount(() => gsap.killTweensOf(root.value?.querySelectorAll('circle') ?? []))
</script>

<template>
  <p class="dots">
    <svg ref="root" :viewBox="`-0.5 -0.5 ${width} 7`" :style="{ aspectRatio: `${width} / 7` }" aria-hidden="true">
      <circle v-for="c in cells" :key="c.key" :cx="c.x" :cy="c.y" :r="OFF" />
    </svg>
    <span class="sr">{{ text }}</span>
    <span class="dots-label">{{ label }}</span>
  </p>
</template>
