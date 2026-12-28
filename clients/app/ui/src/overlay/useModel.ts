import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api as realApi, type Api } from '../api'
import { followLang } from '../i18n'
import { emptyOverlay, type OverlayModel } from '../types'

/** The overlay model from the backend: the current snapshot, then every change. */
export function useOverlayModel(api: Api = realApi) {
  const model = ref<OverlayModel>({ ...emptyOverlay })
  let stop: (() => void) | undefined
  let stopLang: (() => void) | undefined
  onMounted(async () => {
    const update = (m: OverlayModel) => {
      if (m.rev >= model.value.rev) model.value = m
    }
    stop = await api.onOverlay(update)
    stopLang = await followLang(api)
    update(await api.overlayModel())
  })
  onBeforeUnmount(() => {
    stop?.()
    stopLang?.()
  })
  return model
}
