<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { format, said, t } from '../i18n'
import { arrive } from '../motion/motion'
import type { ReceiptLine } from '../types'
import { mark, markWords } from './words'

// The newest lines, which "Undo last" is about; a button opens the rest.
const FITS = 6
const props = defineProps<{ lines: ReceiptLine[] }>()
const open = ref(false)
const folded = computed(() => !open.value && props.lines.length > FITS + 1) // no button to hide a single line
const shown = computed(() => (folded.value ? props.lines.slice(-FITS) : props.lines))
// Lines print one by one. The buttons below never move: only opacity and x change.
const list = ref<HTMLElement | null>(null)
onMounted(() => arrive(list.value?.children, { x: -8, y: 0 }))
const scrolls = computed(() => open.value && props.lines.length > FITS + 1)
</script>

<template>
  <p v-if="!lines.length" class="line">{{ t('receipt.nothing') }}</p>
  <template v-else>
    <button v-if="folded" type="button" class="link" @click="open = true">{{ format('receipt.more', { n: lines.length - FITS }) }}</button>
    <ul ref="list" class="lines" :class="{ scrolls }" :tabindex="scrolls ? 0 : undefined">
      <li v-for="(l, i) in shown" :key="i" :class="'mark-' + mark(l)">
        <span class="what">{{ said(l.text, l.say) }}</span>
        <span class="sr">. </span>
        <span class="mark">{{ markWords(mark(l)) }}</span>
        <span v-if="l.approved" class="soft"><span class="sr">. </span>{{ t('receipt.approved') }}</span>
      </li>
    </ul>
  </template>
</template>
