// What the page says about the user's AI list. The list, the consent and the
// limits are the brain's; which key it gets is the Rust side's (ai.rs).
import { format, lang, t } from './i18n'
import type { AiRoute, AiState, AiView } from './types'

export const nameOf = (id: string) => t('ai.name.' + id)
export const about = (id: string) => t('ai.about.' + id)

/** The AI the next request goes to: the first one that is ready. */
export const active = (list: AiState | null) => list?.routes.find((r) => r.ready) ?? null

export function activeLine(v: AiView, otherBrain: boolean): string {
  if (otherBrain) return t('ai.active.other')
  if (!v.list) return t('ai.active.unset')
  if (!v.list.active) return t('ai.active.demo')
  const r = active(v.list)
  if (!r) return t('ai.active.none')
  return r.leaves_computer ? nameOf(r.id) : format('ai.active.local', { name: nameOf(r.id) })
}

/** Who may get the screen now: every AI that is on and allowed, since the
 * brain moves to the next one when the first can't start. */
export const receivers = (list: AiState | null): string[] =>
  [...new Set((list?.routes ?? []).filter((r) => r.enabled && r.accepted && r.leaves_computer).map((r) => r.receiver))]

/** Who gets the voice: a service the brain uses now. */
export const hearers = (list: AiState | null): string[] =>
  [...new Set((list?.voice ?? []).filter((v) => v.in_use && v.accepted).map((v) => v.receiver))]

/** The voice stays here: a model on this computer was picked, or the brain this
 * app started says it uses no speech service. Unknown is not a yes. */
export const voiceStays = (picked: boolean, v: AiView): boolean =>
  picked || (v.own && !!v.list && !v.list.voice.some((x) => x.job === 'speech' && x.in_use))

export function usd(v: number): string {
  const n = v.toFixed(v > 0 && v < 0.01 ? 4 : 2)
  return '$' + (lang.value === 'nl' ? n.replace('.', ',') : n)
}

export function usageLine(r: AiRoute): string | null {
  if (r.requests_per_day !== null) return format('ai.left', { n: Math.max(0, r.requests_per_day - r.requests_today), all: r.requests_per_day })
  if (r.kind === 'paid' && r.usd_per_day !== null) return format('ai.spent', { n: usd(r.usd_today), all: usd(r.usd_per_day) })
  return r.requests_today > 0 ? format('ai.today', { n: r.requests_today }) : null
}

/** What a row says: off, ready, or the one thing that is missing, and what is left today. */
export function rowLine(r: AiRoute, saved: boolean): string {
  if (!r.enabled) return `${t('ai.off')}. ${about(r.id)}`
  let status = r.status
  if (r.ready) status = t('ai.ready')
  else if (r.needs_key && !saved) status = t('ai.needs_key')
  else if (r.leaves_computer && !r.accepted) status = t('ai.waiting')
  else if (r.needs_key && !r.has_key) status = t('ai.starting') // the brain restarts with the key
  return [status, usageLine(r)].filter(Boolean).join('. ')
}

export type Next = { do: 'setup' } | { do: 'allow'; id: string; receiver: string } | { do: 'fix'; id: string; why: string }

/** The one thing to ask for while no AI is ready; null when one is. A key that
 * is saved but not handed over yet is not missing. */
export function next(v: AiView): Next | null {
  const list = v.list
  if (!v.own || !list?.active || active(list)) return null
  const r = list.routes.find((x) => x.enabled)
  if (!r) return { do: 'setup' }
  if (r.needs_key && !v.saved.includes(r.id)) return r.id === 'openrouter' ? { do: 'setup' } : { do: 'fix', id: r.id, why: t('ai.needs_key') + '.' }
  if (r.leaves_computer && !r.accepted) return { do: 'allow', id: r.id, receiver: r.receiver }
  return { do: 'fix', id: r.id, why: r.needs_key && !r.has_key ? t('ai.starting') + '.' : r.status }
}

export function nextWords(n: Next): string {
  if (n.do === 'setup') return t('ai.next.setup')
  if (n.do === 'allow') return format('ai.next.allow', { name: nameOf(n.id), who: n.receiver })
  return format('ai.next.fix', { name: nameOf(n.id), why: n.why })
}

/** The whole new order after moving `id` by `steps`, or null when nothing moves. */
export function moved(list: AiState, id: string, steps: number): string[] | null {
  const ids = list.routes.map((r) => r.id)
  const from = ids.indexOf(id)
  const to = Math.min(Math.max(0, from + steps), ids.length - 1)
  if (from < 0 || to === from) return null
  ids.splice(from, 1)
  ids.splice(to, 0, id)
  return ids
}

/** "2", "2.50", "2,50" and "$2" are amounts in dollars; anything else is not. */
export function amount(text: string): number | null {
  const s = text.replace(/[$\s]/g, '').replace(',', '.')
  if (!/^\d+(\.\d+)?$/.test(s)) return null
  const v = Number(s)
  return v <= 10_000 ? v : null
}

export const gb = (v: number) => `${v < 10 ? v.toFixed(1) : v.toFixed(0)} GB`
