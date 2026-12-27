<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { gb } from '../ai'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { AiRoute, AiView } from '../types'

// Is Ollama here, which models it has, which one fits, and a download that
// starts only after its size was shown and agreed to.
const props = defineProps<{ api: Pick<Api, 'aiSet' | 'aiCheck' | 'aiDownload' | 'aiDownloadCancel'>; ai: AiView; route: AiRoute }>()
const asking = ref(false)
const answer = computed(() => props.ai.checked.ollama)
const checking = computed(() => props.ai.checking.includes('ollama'))
const running = computed(() => props.ai.download?.state === 'downloading')
const offer = computed(() => (answer.value?.suggested && !answer.value.suggested.installed && !running.value ? answer.value.suggested : null))
const percent = computed(() => Math.round((props.ai.download?.share ?? 0) * 100))
const details = (m: { size_gb: number; fits: boolean; vision: boolean }) =>
  [gb(m.size_gb), !m.fits && t('ai.ollama.big'), !m.vision && t('ai.ollama.blind')].filter(Boolean).join(', ')
function start(name: string, size: number) {
  asking.value = false
  void props.api.aiDownload(name, size)
}
onMounted(() => {
  if (!answer.value && !checking.value) void props.api.aiCheck('ollama')
})
</script>

<template>
  <div class="ai-ollama">
    <p role="status">{{ answer?.message ?? (checking ? t('ai.ollama.looking') : t('ai.ollama.unchecked')) }}</p>
    <div v-if="answer?.models?.length" class="radios" role="radiogroup" :aria-label="t('ai.model')">
      <label v-for="m in answer.models" :key="m.name">
        <input type="radio" name="ollama-model" :value="m.name" :checked="route.model === m.name" :disabled="!m.vision" @change="api.aiSet({ id: 'ollama', model: m.name })" />
        {{ m.name }} <small class="muted">{{ details(m) }}</small>
      </label>
      <p v-if="answer.models.some((m) => !m.vision)" class="muted">{{ t('ai.ollama.blind.note') }}</p>
    </div>
    <small v-if="answer && answer.status !== 'ok'" class="muted selectable">{{ t('ai.ollama.get') }}</small>
    <template v-if="offer">
      <button v-if="!asking" type="button" data-action="offer" @click="asking = true">{{ format('ai.ollama.offer', { name: offer.name, gb: gb(offer.size_gb) }) }}</button>
      <div v-else class="ai-consent">
        <span>{{ format('ai.ollama.ask', { name: offer.name, gb: gb(offer.size_gb) }) }}</span>
        <div class="row2">
          <button type="button" class="primary" data-action="download" @click="start(offer.name, offer.size_gb)">{{ format('ai.ollama.yes', { gb: gb(offer.size_gb) }) }}</button>
          <button type="button" data-action="not-now" @click="asking = false">{{ t('ai.ollama.no') }}</button>
        </div>
      </div>
    </template>
    <div v-if="running && ai.download">
      <label>{{ format('ai.ollama.running', { name: ai.download.model }) }} <progress max="100" :value="percent">{{ percent }}%</progress> {{ percent }}%</label>
      <button type="button" data-action="cancel" :aria-label="t('ai.ollama.cancel')" @click="api.aiDownloadCancel()">{{ t('stt.cancel') }}</button>
    </div>
    <p v-else-if="ai.download?.state === 'failed'" class="error" role="alert">{{ ai.download.doing }}</p>
    <p v-else-if="ai.download?.state === 'cancelled'" class="muted">{{ t('ai.ollama.cancelled') }}</p>
    <button type="button" data-action="again" :disabled="checking" @click="api.aiCheck('ollama')">{{ t('ai.again') }}</button>
  </div>
</template>
