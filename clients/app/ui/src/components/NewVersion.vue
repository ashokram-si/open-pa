<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { NewVersion } from '../types'

// One quiet line when there is a newer version: the address of its page.
// Nothing is asked while the setting is off, and nothing is ever downloaded.
const props = defineProps<{ api: Pick<Api, 'newVersion' | 'settingsSet'>; on: boolean }>()
const found = ref<NewVersion | null>(null)
// The brain asks GitHub at most once a day, however often this looks.
const EVERY_MS = 6 * 3600 * 1000
let timer: ReturnType<typeof setInterval> | undefined

async function look() {
  if (!props.on) return
  try {
    const answer = await props.api.newVersion()
    found.value = props.on ? answer : null
  } catch {
    found.value = null
  }
}
async function later() {
  const version = found.value?.version
  found.value = null
  if (version) await props.api.settingsSet({ version_seen: version }).catch(() => {})
}
onMounted(() => {
  void look()
  timer = setInterval(() => void look(), EVERY_MS)
})
onBeforeUnmount(() => clearInterval(timer))
watch(() => props.on, (on) => {
  found.value = null
  if (on) void look()
})
</script>

<template>
  <p v-if="found" class="muted" role="status" data-testid="new-version">
    {{ format('version.new', { version: found.version }) }}
    <span class="selectable">{{ found.url.replace('https://', '') }}</span>
    <button type="button" data-testid="version-later" @click="later">{{ t('version.later') }}</button>
  </p>
</template>
