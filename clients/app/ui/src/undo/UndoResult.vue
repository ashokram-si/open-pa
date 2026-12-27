<script setup lang="ts">
import { computed } from 'vue'
import { format, t } from '../i18n'
import type { ReceiptsModel } from '../types'
import { headline, kept, problem } from './words'

// How the undo went: what was left as it is and why.
const props = defineProps<{ model: ReceiptsModel }>()
const left = computed(() => (props.model.report ? kept(props.model.report) : []))
</script>

<template>
  <p v-if="problem(model)" class="strong bad" data-testid="problem">{{ problem(model) }}</p>
  <template v-if="model.report">
    <p class="strong" data-testid="headline">{{ headline(model.report) }}</p>
    <div v-if="left.length" class="kept" :class="{ scrolls: left.length > 2 }" :tabindex="left.length > 2 ? 0 : undefined">
      <div v-for="(k, i) in left" :key="i" class="box">
        <p>{{ k.times > 1 ? format('undo.kept.times', { why: k.why, n: k.times }) : k.why }}</p>
        <p v-if="k.now !== null"><span class="soft">{{ t('undo.kept.now') }}</span><strong>{{ k.now }}</strong></p>
        <p v-if="k.ours !== null"><span class="soft">{{ t('undo.kept.ours') }}</span><strong>{{ k.ours }}</strong></p>
      </div>
    </div>
  </template>
</template>
