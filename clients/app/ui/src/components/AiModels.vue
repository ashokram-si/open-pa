<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { active, activeLine, moved, nameOf, next, nextWords, rowLine, usageLine } from '../ai'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { AiView, BrainStatus } from '../types'
import AiConsent from './AiConsent.vue'
import AiDetail, { type AiApi } from './AiDetail.vue'

// Settings, Models: the AI in use and the list in its order. Every change goes
// to the brain, which keeps the list; this app keeps only the keys.
const props = defineProps<{ api: AiApi & Pick<Api, 'aiView'>; ai: AiView; brain: BrainStatus }>()
const open = ref<string | null>(null)
const list = computed(() => (props.ai.own && props.ai.list?.active ? props.ai.list : null))
const inUse = computed(() => (list.value ? active(list.value) : null))
/** A brain this app did not start answers. */
const other = computed(() => !props.ai.own && props.brain.state === 'connected')
const missing = computed(() => next(props.ai))
// No hosted voice service can be picked here; a yes given elsewhere can be taken back.
const voices = computed(() => list.value?.voice.filter((v) => v.accepted || v.in_use) ?? [])

async function move(id: string, steps: number) {
  const order = list.value && moved(list.value, id, steps)
  if (!order) return
  await props.api.aiSet({ order })
  await nextTick()
  document.getElementById('ai-row-' + id)?.focus()
}
onMounted(() => void props.api.aiView())
</script>

<template>
  <section class="ai" data-testid="ai-models">
    <div class="ai-consent" data-testid="ai-active">
      <small class="muted">{{ t('ai.active') }}</small>
      <strong>{{ activeLine(ai, other) }}</strong>
      <template v-if="inUse">
        <span>{{ inUse.leaves_computer ? format('ai.goes_to', { who: inUse.receiver }) : t('ai.stays') }}</span>
        <span v-if="usageLine(inUse)">{{ usageLine(inUse) }}</span>
      </template>
      <span v-else-if="missing">{{ nextWords(missing) }}</span>
    </div>
    <p v-if="ai.problem" class="error" role="alert">{{ ai.problem }}</p>
    <p v-if="other">{{ t('ai.other_brain') }}</p>
    <p v-else-if="!ai.own || !ai.list" class="muted">{{ brain.state === 'disconnected' ? brain.detail : t('ai.loading') }}</p>
    <template v-if="list">
      <h3>{{ t('ai.list') }}</h3>
      <p class="muted">{{ t('ai.list.hint') }}</p>
      <ol class="ai-rows">
        <li v-for="(r, i) in list.routes" :key="r.id" :data-ai="r.id" :class="{ on: r.id === inUse?.id }">
          <div class="ai-row">
            <button
              :id="'ai-row-' + r.id"
              type="button"
              class="ai-name"
              :aria-expanded="open === r.id"
              @click="open = open === r.id ? null : r.id"
              @keydown.alt.up.prevent="move(r.id, -1)"
              @keydown.alt.down.prevent="move(r.id, 1)"
            >
              <strong>{{ nameOf(r.id) }}</strong>
              <em v-if="r.id === inUse?.id">{{ t('ai.in_use') }}</em>
              <em v-if="!r.leaves_computer">{{ t('ai.on_computer') }}</em>
              <small>{{ rowLine(r, ai.saved.includes(r.id)) }}</small>
            </button>
            <button type="button" data-action="up" :disabled="i === 0" :aria-label="format('ai.up', { name: nameOf(r.id) })" @click="move(r.id, -1)">↑</button>
            <button type="button" data-action="down" :disabled="i === list.routes.length - 1" :aria-label="format('ai.down', { name: nameOf(r.id) })" @click="move(r.id, 1)">↓</button>
            <input type="checkbox" role="switch" :checked="r.enabled" :aria-label="format('ai.use', { name: nameOf(r.id) })" @change="api.aiSet({ id: r.id, enabled: ($event.target as HTMLInputElement).checked })" />
          </div>
          <AiDetail v-if="open === r.id" :api="api" :ai="ai" :route="r" />
        </li>
      </ol>
      <template v-if="voices.length">
        <h3>{{ t('ai.voices') }}</h3>
        <p class="muted">{{ t('ai.voices.hint') }}</p>
        <AiConsent v-for="v in voices" :key="v.id" :receiver="v.receiver" :accepted="v.accepted" leaves :what="t(v.job === 'live' ? 'ai.hears_live' : 'ai.hears')" @allow="api.aiAllow(v.id, $event)" @withdraw="api.aiWithdraw(v.id)" />
      </template>
      <p class="muted">{{ t('ai.keys.note') }}</p>
    </template>
  </section>
</template>
