import { onBeforeUnmount, onMounted, ref } from 'vue'
import type { Api } from '../api'

/** Tells the window how high the card in it is, whenever that changes. */
export function useFit(api: Api) {
  const root = ref<HTMLElement | null>(null)
  let watch: ResizeObserver | undefined
  onMounted(() => {
    if (!root.value || typeof ResizeObserver === 'undefined') return
    watch = new ResizeObserver(() => {
      const height = root.value?.offsetHeight ?? 0
      if (height > 0) void api.fitCard(height)
    })
    watch.observe(root.value)
  })
  onBeforeUnmount(() => watch?.disconnect())
  return root
}
