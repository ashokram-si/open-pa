<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { nameOf } from '../ai'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { AiRoute, AiView } from '../types'
import AiConsent from './AiConsent.vue'
import AiField from './AiField.vue'
import AiKey from './AiKey.vue'
import AiOllama from './AiOllama.vue'

// Everything about one AI: its key, model, limit, and the yes to who receives
// the screen. The first-run page shows the same, so both say the same.
export type AiApi = Pick<Api, 'aiSet' | 'aiAllow' | 'aiWithdraw' | 'aiCheck' | 'aiDownload' | 'aiDownloadCancel' | 'aiKeySave' | 'aiKeyRemove'>
const props = defineProps<{ api: AiApi; ai: AiView; route: AiRoute }>()
const id = computed(() => props.route.id)
const takesKey = computed(() => !!props.ai.known.find((k) => k.id === id.value)?.key)
const checking = computed(() => props.ai.checking.includes(id.value))
const set = (settings: Record<string, unknown>) => void props.api.aiSet({ id: id.value, ...settings })
onMounted(() => {
  if (id.value === 'codex' && !props.ai.checked.codex && !checking.value) void props.api.aiCheck('codex')
})
</script>

<template>
  <div class="ai-detail">
    <template v-if="id === 'openrouter'">
      <ol v-if="!ai.saved.includes(id)" class="selectable">
        <li v-for="n in 3" :key="n">{{ t('ai.free.' + n) }}</li>
      </ol>
      <p class="muted">{{ t('ai.free.note') }}</p>
    </template>
    <AiField v-if="id === 'custom' || id === 'ollama-remote'" :id="id + '-address'" :label="t('ai.address')" :value="route.base_url" placeholder="https://example.com/v1" @save="set({ base_url: $event })" />
    <AiKey v-if="takesKey" :api="api" :ai="ai" :route="route" />
    <template v-if="id === 'codex'">
      <p role="status">{{ checking ? t('ai.key.checking') : (ai.checked.codex?.message ?? t('ai.ollama.unchecked')) }}</p>
      <button type="button" data-action="again" :disabled="checking" @click="api.aiCheck('codex')">{{ t('ai.again') }}</button>
      <button v-if="route.accepted" type="button" data-action="try" :disabled="checking" @click="api.aiCheck('codex', true)">{{ t('ai.codex.try') }}</button>
      <p v-if="route.accepted" class="muted">{{ t('ai.codex.try.note') }}</p>
      <p class="muted">{{ t('ai.codex.note') }}</p>
    </template>
    <AiOllama v-else-if="id === 'ollama'" :api="api" :ai="ai" :route="route" />
    <template v-else>
      <AiField :id="id + '-model'" :label="t('ai.model')" :value="route.model" @save="set({ model: $event })" />
      <p v-if="!route.vision && route.model" class="muted">{{ t('ai.blind') }}</p>
    </template>
    <template v-if="id === 'gemini'">
      <div class="row2" role="radiogroup" :aria-label="t('ai.gemini.plan')">
        <span>{{ t('ai.gemini.plan') }}</span>
        <label v-for="tier in ['free', 'paid']" :key="tier">
          <input type="radio" name="gemini-tier" :value="tier" :checked="(route.kind === 'paid' ? 'paid' : 'free') === tier" @change="set({ tier })" />
          {{ t('ai.gemini.' + tier) }}
        </label>
      </div>
      <template v-if="route.kind !== 'paid'">
        <p>{{ t('ai.gemini.note') }}</p>
        <label class="check"><input type="checkbox" :checked="route.region_ok" @change="set({ region_ok: ($event.target as HTMLInputElement).checked })" /> {{ t('ai.gemini.region') }}</label>
      </template>
    </template>
    <template v-if="route.kind === 'paid'">
      <AiField :id="id + '-limit'" money :label="t('ai.limit')" :value="route.usd_per_day" @save="set({ usd_per_day: $event })" />
      <p v-if="route.usd_per_day === null" data-testid="limit-first">{{ t('ai.limit.first') }}</p>
      <p v-if="route.price_from === null">{{ t('ai.price.unknown') }}</p>
      <template v-if="route.price_from !== 'list' || route.usd_in === null">
        <AiField :id="id + '-in'" money :label="t('ai.price.in')" :value="route.usd_in" @save="set({ usd_in: $event })" />
        <AiField :id="id + '-out'" money :label="t('ai.price.out')" :value="route.usd_out" @save="set({ usd_out: $event })" />
      </template>
      <p class="muted">{{ format('ai.price.note', { name: nameOf(id) }) }}</p>
    </template>
    <label v-if="typeof route.training === 'boolean'" class="check"><input type="checkbox" data-testid="training" :checked="route.training" @change="set({ training: ($event.target as HTMLInputElement).checked })" /> {{ t('ai.training') }}</label>
    <p v-if="route.warning" data-testid="warning">{{ route.warning }}</p>
    <AiConsent :receiver="route.receiver" :accepted="route.accepted" :leaves="route.leaves_computer" :what="t('ai.sees')" @allow="api.aiAllow(id, $event)" @withdraw="api.aiWithdraw(id)" />
  </div>
</template>
