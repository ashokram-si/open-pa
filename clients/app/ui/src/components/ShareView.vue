<script setup lang="ts">
import { computed } from 'vue'
import type { Api } from '../api'
import { active, hearers, receivers } from '../ai'
import { t } from '../i18n'
import type { AiView, SettingsView } from '../types'

// What is sent, and to whom. Nothing is sent before this is read (the backend
// refuses a request until then). Each company also needs its own yes, by name,
// in the AI list.
const props = defineProps<{ api: Pick<Api, 'acceptConsent'>; view: SettingsView; ai: AiView }>()
const emit = defineEmits<{ accepted: [SettingsView] }>()
const who = computed(() => receivers(props.ai.list))
const voice = computed(() => hearers(props.ai.list))

async function accept() {
  emit('accepted', await props.api.acceptConsent())
}
</script>

<template>
  <section class="share" data-testid="share">
    <h2>{{ t('share.title') }}</h2>
    <ul>
      <li>{{ t('share.sends.screen') }}</li>
      <li>{{ t('share.sends.request') }}</li>
    </ul>
    <p>
      <strong>{{ t('share.to') }}:</strong>
      {{ who.length ? who.join(', ') : active(ai.list) ? t('share.sends.local') : t('share.none') }}
    </p>
    <p v-if="voice.length"><strong>{{ t('share.voice') }}:</strong> {{ voice.join(', ') }}</p>
    <p>{{ t('share.each') }}</p>
    <p class="muted">{{ t('share.private') }} {{ t('share.stop') }}</p>
    <p v-if="view.settings.consent_given" class="muted" data-testid="accepted">{{ t('share.accepted') }}</p>
    <button v-else type="button" data-testid="accept" @click="accept">{{ t('share.accept') }}</button>
  </section>
</template>
