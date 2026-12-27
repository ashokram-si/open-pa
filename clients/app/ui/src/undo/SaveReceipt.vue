<script setup lang="ts">
import { ref } from 'vue'
import type { Api } from '../api'
import { format, t } from '../i18n'
import type { Receipt } from '../types'

// "Save as file": first what the file will hold, then one more press.
const props = defineProps<{ api: Pick<Api, 'receiptSave'>; file: NonNullable<Receipt['file']> }>()
const asking = ref(false)
const said = ref('')
const failed = ref(false)

function warning(): string {
  const { holds } = props.file
  const files = holds.includes('files')
  if (holds.includes('text')) return t(files ? 'receipt.save.holds.both' : 'receipt.save.holds.text')
  return files ? t('receipt.save.holds.files') : t('receipt.save.holds.none')
}
async function save() {
  asking.value = false
  try {
    said.value = format('receipt.save.done', { name: await props.api.receiptSave() })
    failed.value = false
  } catch {
    said.value = t('receipt.save.failed')
    failed.value = true
  }
}
</script>

<template>
  <div class="save">
    <template v-if="asking">
      <p id="save-ask" class="soft">{{ warning() }} {{ t('receipt.save.where') }}</p>
      <div class="row" role="group" aria-labelledby="save-ask">
        <button type="button" data-action="save-yes" @click="save">{{ t('receipt.save.yes') }}</button>
        <button type="button" data-action="save-no" @click="asking = false">{{ t('receipt.save.no') }}</button>
      </div>
    </template>
    <button v-else type="button" data-action="save" aria-describedby="save-said" @click="asking = true; said = ''">{{ t('receipt.save') }}</button>
    <p id="save-said" :class="failed ? 'strong bad' : 'soft'" role="status">{{ said }}</p>
  </div>
</template>
