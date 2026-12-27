<script setup lang="ts">
import { t } from '../i18n'

// The user's yes for one company: its name word for word, then Allow. Next to
// the button it always says who receives what.
defineProps<{ receiver: string; accepted: boolean; what: string; leaves: boolean }>()
const emit = defineEmits<{ allow: [string]; withdraw: [] }>()
</script>

<template>
  <p v-if="!leaves" class="ai-consent" data-testid="stays">{{ t('ai.stays') }}</p>
  <div v-else class="ai-consent" data-testid="consent">
    <small class="muted">{{ accepted ? t('ai.allowed') : t('ai.who') }}</small>
    <strong data-testid="receiver">{{ receiver }}</strong>
    <span>{{ what }}</span>
    <button v-if="accepted" type="button" data-action="withdraw" :aria-label="`${t('ai.withdraw')}: ${receiver}`" @click="emit('withdraw')">{{ t('ai.withdraw') }}</button>
    <button v-else type="button" class="primary" data-action="allow" :aria-label="`${t('ai.allow')}: ${receiver}`" @click="emit('allow', receiver)">{{ t('ai.allow') }}</button>
  </div>
</template>
