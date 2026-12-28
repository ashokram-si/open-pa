<script setup lang="ts">
import { t } from '../i18n'
import OverviewApp from './OverviewApp.vue'
import type { Overview } from './types'

defineProps<{ data: Overview | null; failed: boolean }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <OverviewApp v-if="data" :data="data" />
  <main v-else class="ov ov-wait">
    <p v-if="failed" role="alert">{{ t('over.failed') }} <button type="button" @click="$emit('retry')">{{ t('over.retry') }}</button></p>
  </main>
</template>
