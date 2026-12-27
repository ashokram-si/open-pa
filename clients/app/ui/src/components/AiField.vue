<script setup lang="ts">
import { computed, ref } from 'vue'
import { amount } from '../ai'
import { format, lang, t } from '../i18n'

// A text or a dollar amount: a draft until Enter or Save, so a half-typed
// value is never used.
const props = defineProps<{ id: string; label: string; value: string | number | null; money?: boolean; placeholder?: string }>()
const emit = defineEmits<{ save: [string | number] }>()
const draft = ref<string | null>(null)
const shown = computed(() => {
  if (props.value === null) return ''
  if (typeof props.value === 'string') return props.value
  const n = Number.isInteger(props.value * 100) ? props.value.toFixed(2) : String(props.value)
  return lang.value === 'nl' ? n.replace('.', ',') : n
})
const typed = computed(() => (props.money ? amount(draft.value ?? '') : (draft.value ?? '').trim() || null))
const changed = computed(() => draft.value !== null && draft.value !== shown.value && draft.value.trim() !== '')
function save() {
  if (!changed.value || typed.value === null) return
  if (typed.value !== props.value) emit('save', typed.value)
  draft.value = null
}
</script>

<template>
  <div class="ai-field">
    <label :for="id">{{ label }}<template v-if="money"> ($)</template></label>
    <input
      :id="id"
      type="text"
      :inputmode="money ? 'decimal' : undefined"
      :class="{ money }"
      :value="draft ?? shown"
      :placeholder="money ? '0.00' : placeholder"
      maxlength="300"
      spellcheck="false"
      autocomplete="off"
      :aria-describedby="changed && typed === null ? id + '-bad' : undefined"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.enter.prevent="save"
    />
    <button v-if="changed" type="button" :disabled="typed === null" :aria-label="format('ai.save', { name: label })" @click="save">{{ t('ai.save.short') }}</button>
    <small v-if="changed && typed === null" :id="id + '-bad'" class="error">{{ t('ai.amount.bad') }}</small>
  </div>
</template>
