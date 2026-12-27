<script setup lang="ts">
import { computed, ref } from 'vue'
import { nameOf } from '../ai'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { AiRoute, AiView, KeyAnswer } from '../types'

const props = defineProps<{ api: Pick<Api, 'aiKeySave' | 'aiKeyRemove' | 'aiCheck'>; ai: AiView; route: AiRoute }>()
// What is typed lives here only until it is saved; a stored key is never read back.
const draft = ref('')
const replacing = ref(false)
const busy = ref(false)
const answer = ref<KeyAnswer | null>(null)
const failed = ref('')

const name = computed(() => nameOf(props.route.id))
const saved = computed(() => props.ai.saved.includes(props.route.id))
const page = computed(() => props.ai.known.find((k) => k.id === props.route.id)?.key_page ?? null)
const checked = computed(() => props.ai.checked[props.route.id])
const checking = computed(() => props.ai.checking.includes(props.route.id))

async function save(unchecked: boolean) {
  if (!draft.value.trim() || busy.value) return
  busy.value = true
  failed.value = ''
  answer.value = null
  try {
    answer.value = await props.api.aiKeySave(props.route.id, draft.value, unchecked)
    if (answer.value.saved) {
      draft.value = ''
      replacing.value = false
    }
  } catch (e) {
    failed.value = String(e)
  } finally {
    busy.value = false
  }
}
async function remove() {
  answer.value = null
  failed.value = ''
  try {
    await props.api.aiKeyRemove(props.route.id)
  } catch (e) {
    failed.value = String(e)
  }
}
</script>

<template>
  <div class="ai-key">
    <div v-if="saved && !replacing" class="row2">
      <span>{{ t('ai.key.saved') }}</span>
      <button v-if="route.accepted && route.has_key" type="button" data-action="check" :disabled="checking" @click="api.aiCheck(route.id)">
        {{ checking ? t('ai.key.checking') : t('ai.key.check') }}
      </button>
      <button type="button" data-action="replace" @click="replacing = true">{{ t('ai.key.replace') }}</button>
      <button type="button" data-action="remove" @click="remove">{{ t('ai.key.remove') }}</button>
    </div>
    <template v-else>
      <div class="row2">
        <input
          v-model="draft"
          type="password"
          autocomplete="off"
          :placeholder="format('ai.key.paste', { name })"
          :aria-label="format('ai.key.paste', { name })"
          @input="answer = null"
          @keydown.enter.prevent="save(false)"
        />
        <button type="button" data-action="save" :disabled="!draft.trim() || busy" @click="save(false)">{{ busy ? t('ai.key.checking') : t('ai.key.save') }}</button>
      </div>
      <small v-if="page && route.id !== 'openrouter'" class="muted selectable">{{ format('ai.key.page', { url: page.replace('https://', '') }) }}</small>
    </template>
    <p v-if="failed" class="error" role="alert">{{ failed }}</p>
    <p v-else-if="answer?.message" :class="{ error: !answer.saved }" role="status" data-testid="key-answer">{{ answer.message }}</p>
    <p v-else-if="checked && saved" role="status">{{ checked.message }}</p>
    <button v-if="answer && !answer.saved && draft.trim()" type="button" data-action="unchecked" @click="save(true)">{{ t('ai.key.unchecked') }}</button>
  </div>
</template>
