import { createApp, h, ref, shallowRef } from 'vue'
import { langFromLocale, setLang, tables } from '../i18n'
import '../style.css'
import OverviewPage from './OverviewPage.vue'
import type { Lang } from '../types'
import type { Overview } from './types'

// The Mac app shows this page in a web view that can load nothing else, and
// hands it the numbers. `scripts/overview.mjs` packs it into one file.
declare global {
  interface Window {
    openpa: { show(data: Overview | null, lang?: Lang): void }
    webkit?: { messageHandlers: { overview?: { postMessage(m: string): void } } }
  }
}
const data = shallowRef<Overview | null>(null)
const failed = ref(false)
const say = (m: string) => window.webkit?.messageHandlers.overview?.postMessage(m)
setLang(langFromLocale(navigator.language))
document.documentElement.classList.add('mac')
window.openpa = {
  show(d, l) {
    setLang(l && l in tables ? l : langFromLocale(navigator.language)) // the one picked in Settings
    failed.value = !d
    if (d) data.value = d
  },
}
createApp({ render: () => h(OverviewPage, { data: data.value, failed: failed.value, onRetry: () => say('load') }) }).mount('#app')
say('load')
