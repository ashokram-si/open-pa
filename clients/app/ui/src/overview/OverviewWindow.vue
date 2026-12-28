<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api as realApi, type Api } from '../api'
import { langFromLocale, setLang } from '../i18n'
import OverviewPage from './OverviewPage.vue'
import type { Overview } from './types'

// Windows: asks the brain for the numbers, and again when a receipt changes.
const props = withDefaults(defineProps<{ api?: Pick<Api, 'boot' | 'overview' | 'onReceipts'> }>(), { api: () => realApi })
const data = ref<Overview | null>(null)
const failed = ref(false)
let stop: (() => void) | undefined
let timer: ReturnType<typeof setTimeout> | undefined
let turn = 0

async function load() {
  const mine = ++turn
  try {
    const got = await props.api.overview()
    if (mine === turn) [data.value, failed.value] = [got, false]
  } catch {
    if (mine === turn) failed.value = true
  }
}
onMounted(async () => {
  setLang((await props.api.boot(navigator.language).catch(() => null))?.lang ?? langFromLocale(navigator.language))
  stop = await props.api.onReceipts(() => {
    clearTimeout(timer)
    timer = setTimeout(load, 400)
  })
  await load()
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  stop?.()
})
</script>

<template>
  <OverviewPage :data="data" :failed="failed" @retry="load" />
</template>
