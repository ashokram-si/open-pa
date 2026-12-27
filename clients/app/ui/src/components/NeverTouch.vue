<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { Api } from '../api'
import { format, t } from '../i18n'

// Settings > Privacy: the apps Open PA never touches. Password managers and
// Open PA itself are always on the list; the user adds and removes the rest.
const props = defineProps<{ api: Pick<Api, 'listApps'>; apps: string[]; unread: boolean }>()
const emit = defineEmits<{ change: [string[]] }>()
const running = ref<string[]>([])
const chosen = ref('')

async function refresh() {
  try {
    // The app leaves the ones on the list out by itself.
    running.value = [...new Set((await props.api.listApps()).map((a) => a.name))]
  } catch {
    running.value = []
  }
}
function add() {
  if (chosen.value && !props.apps.includes(chosen.value)) emit('change', [...props.apps, chosen.value])
  chosen.value = ''
}
onMounted(refresh)
</script>

<template>
  <h3>{{ t('never.title') }}</h3>
  <p class="muted">{{ t('never.hint') }}</p>
  <p class="muted" data-testid="never-always">{{ t('never.always') }}</p>
  <div v-if="unread" data-testid="never-unread">
    <p role="alert">{{ t('never.unread') }}</p>
    <button type="button" data-testid="never-new" @click="emit('change', [])">{{ t('never.new') }}</button>
  </div>
  <ul v-else-if="apps.length" class="notes" data-testid="never-list">
    <li v-for="app in apps" :key="app">
      <strong>{{ app }}</strong>
      <button type="button" :aria-label="format('never.remove_app', { name: app })" @click="emit('change', apps.filter((a) => a !== app))">{{ t('never.remove') }}</button>
    </li>
  </ul>
  <div v-if="!unread" class="row2">
    <select v-model="chosen" :aria-label="t('never.pick')" data-testid="never-pick" @focus="refresh">
      <option value="">{{ t('never.pick') }}</option>
      <option v-for="a in running.filter((a) => !apps.includes(a))" :key="a" :value="a">{{ a }}</option>
    </select>
    <button type="button" data-testid="never-add" :disabled="!chosen" @click="add">{{ t('never.add') }}</button>
  </div>
</template>
