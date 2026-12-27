<script setup lang="ts">
import { computed } from 'vue'
import { next, nextWords } from '../ai'
import type { Api } from '../api'
import { t } from '../i18n'
import type { AiView } from '../types'

// While no AI is ready: what is missing, and one button for it.
const props = defineProps<{ api: Pick<Api, 'aiAllow'>; ai: AiView }>()
const emit = defineEmits<{ open: [] }>()
const missing = computed(() => next(props.ai))
</script>

<template>
  <div v-if="missing" class="ai-consent" data-testid="ai-next">
    <span>{{ nextWords(missing) }}</span>
    <div class="row2">
      <template v-if="missing.do === 'allow'">
        <button type="button" class="chip primary" data-action="allow" :aria-label="`${t('ai.allow')}: ${missing.receiver}`" @click="api.aiAllow(missing.id, missing.receiver)">{{ t('ai.allow') }}</button>
        <button type="button" class="chip" data-action="open" @click="emit('open')">{{ t('ai.next.others') }}</button>
      </template>
      <button v-else type="button" class="chip primary" data-action="open" @click="emit('open')">{{ t('ai.next.open') }}</button>
    </div>
  </div>
</template>
