// Every word the user reads about undo, made from what the brain's journal
// says; nothing is taken from what the AI said it did. The same rules as the
// Mac app's ReceiptModel.swift.
import { format, lang, said, t } from '../i18n'
import type { Receipt, ReceiptLine, ReceiptsModel, UndoReport } from '../types'

export type Mark = 'done' | 'undone' | 'fixed' | 'not_done' | 'unclear'

export function mark(l: ReceiptLine): Mark {
  if (l.state === 'undone' || l.state === 'unclear') return l.state
  if (l.state === 'not done') return 'not_done'
  return l.can_undo ? 'done' : 'fixed'
}

export const markWords = (m: Mark): string => t('receipt.mark.' + m)

/** The red stamp: every change that was made is undone. Anything kept, final
 *  or unclear is still there, so then there is no stamp. */
export function isStamped(r: Receipt): boolean {
  const made = r.lines.filter((l) => l.state !== 'not done')
  return made.length > 0 && made.every((l) => l.state === 'undone')
}

export const changes = (n: number): string => (n === 1 ? t('undo.changes.one') : format('undo.changes.many', { n }))

export function ending(r: Receipt): string | null {
  const key = { stopped: 'stopped', failed: 'failed', interrupted: 'interrupted', 'still running': 'running', paused: 'paused', 'not recorded': 'unsaved' }[r.outcome]
  return key ? t('receipt.end.' + key) : null
}

export function ai(r: Receipt): string {
  if (['', 'no AI', 'none'].includes(r.provider)) return t('receipt.ai.none')
  if (r.provider === 'not known') return t('receipt.ai.unknown')
  return r.local ? format('receipt.ai.local', { name: r.provider }) : r.provider
}

export function sent(r: Receipt): string {
  if (r.local) return t('receipt.sent.local')
  if (!r.sent) return t('receipt.sent.unknown')
  const what = Object.entries(r.sent)
    .filter(([, n]) => n > 0)
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([k, n]) => lang.value !== 'en' && t('over.sent.' + k) !== 'over.sent.' + k ? `${t('over.sent.' + k)}: ${n}` : `${n} ${n === 1 && k.endsWith('s') ? k.slice(0, -1) : k}`)
  return what.length ? what.join(', ') : t('receipt.sent.nothing')
}

export const dollars = (usd: number) => (usd < 0.0001 ? t('receipt.cost.tiny') : `$${usd.toFixed(usd < 0.1 ? 4 : 2)}`)

/** What it cost, only as the AI services said it. Null: no line. */
export function cost(r: Receipt): string | null {
  const c = r.cost
  if (!c) return null
  const said: string[] = []
  if (c.reported) said.push(c.usd > 0 ? format('receipt.cost.usd', { usd: dollars(c.usd) }) : t('receipt.cost.free'))
  if (c.plan) said.push(format('receipt.cost.plan', { n: c.plan }))
  if (c.unknown) said.push(said.length ? format('receipt.cost.rest', { n: c.unknown }) : t('receipt.cost.unknown'))
  return said.join('; ') || null
}

export function headline(r: UndoReport): string {
  const n = (outcome: string) => r.rows.filter((row) => row.outcome === outcome).length
  const left = n('conflict')
  const unsure = n('unknown')
  const final = n('not_possible')
  const undone = format('undo.head.undone', { changes: changes(r.undone) })
  if (left + unsure + final === 0) {
    if (r.stopped) return (r.undone > 0 ? undone + ' ' : '') + t('undo.head.partly')
    return r.undone === 0 ? t('undo.head.nothing') : undone
  }
  if (r.undone === 0 && left === 0) {
    if (final === 0) return t(unsure === 1 ? 'undo.head.unsure.one' : 'undo.head.unsure.many')
    // "Undo last" stops there; "Undo everything" does not.
    if (unsure === 0) return t(r.stopped ? 'undo.blocked.final' : final === 1 ? 'undo.head.final.one' : 'undo.head.final.many')
  }
  const out = [r.undone === 0 ? t('undo.head.none') : undone]
  if (left > 0) out.push(format(left === 1 ? 'undo.head.left.one' : 'undo.head.left.many', { n: left }))
  if (unsure > 0) out.push(format('undo.head.unsure', { n: unsure }))
  if (final > 0) out.push(format('undo.head.final', { n: final }))
  return out.join(' ')
}

/** Something that was left as it is, and why: with what is there now and what
 *  Open PA left, when it changed since. */
export interface Kept {
  why: string
  ours: string | null
  now: string | null
  times: number
}

export function kept(r: UndoReport): Kept[] {
  const out: Kept[] = []
  for (const row of r.rows) {
    if (row.outcome !== 'conflict' && row.outcome !== 'unknown') continue
    const app = row.kind === 'ui.open' || row.kind === 'app'
    const version = (v: unknown) => (v === null || v === undefined ? null : shown(v, app))
    const why = (row.reason && said(row.reason, row.say)) || t(row.outcome === 'conflict' ? 'undo.kept.changed' : 'undo.head.unsure.one')
    const k: Kept = { why, ours: version(row.ours), now: version(row.now), times: 1 }
    // The same reason again, with nothing to compare, is said once.
    const same = k.ours === null && k.now === null && out.find((o) => o.why === why && o.ours === null && o.now === null)
    if (same) same.times += 1
    else out.push(k)
  }
  return out
}

export function shown(v: unknown, app = false): string {
  if (typeof v === 'string') return v === '' ? t('undo.value.empty') : v
  if (typeof v === 'boolean') return t(app ? (v ? 'undo.value.open' : 'undo.value.closed') : v ? 'undo.value.on' : 'undo.value.off')
  if (typeof v === 'number') return String(v)
  return t('undo.value.hidden')
}

export function problem(m: ReceiptsModel): string | null {
  if (!m.problem) return null
  if (m.problem.code === 'refused') return m.problem.detail
  return t('undo.problem.' + m.problem.code)
}

/** Changes that stay whatever the answer to the undo shortcut is. */
export function staying(r: Receipt): string | null {
  const n = r.lines.filter((l) => ['fixed', 'unclear'].includes(mark(l))).length
  if (n === 0 || r.can_undo === 0) return null
  return n === 1 ? t('undo.ask.stays.one') : format('undo.ask.stays.many', { n })
}

export function age(started: number, now = Date.now() / 1000): string {
  const m = Math.floor(Math.max(0, now - started) / 60)
  if (m < 1) return t('undo.age.now')
  if (m < 60) return m === 1 ? t('undo.age.minute') : format('undo.age.minutes', { n: m })
  const h = Math.floor(m / 60)
  if (h < 48) return h === 1 ? t('undo.age.hour') : format('undo.age.hours', { n: h })
  return format('undo.age.days', { n: Math.floor(h / 24) })
}

export const askTitle = (r: Receipt): string => t(r.can_undo > 0 ? 'undo.ask.title' : 'undo.ask.final')

/** How to undo later: the words that are heard best, and the keys. */
export const hint = (keys: string | null): string =>
  format(keys ? 'undo.hint.keys' : 'undo.hint', { phrase: t('undo.phrase'), keys: keys ?? '' })

/** "undo that" -> "Undo that?", with the keys that show what it would undo. */
export function question(text: string, keys: string | null = null): string {
  const asked = `${text.charAt(0).toUpperCase()}${text.slice(1)}?`
  return keys ? format('heard.ask_keys', { question: asked, keys }) : asked
}

/** What a key does while the card asks. Anything typed closes it: the user
 *  was writing somewhere else. */
export function askKey(e: Pick<KeyboardEvent, 'key' | 'repeat' | 'ctrlKey' | 'altKey' | 'metaKey' | 'shiftKey'>, tabbed: boolean): 'undo' | 'close' | 'pass' | 'nothing' {
  const held = e.ctrlKey || e.altKey || e.metaKey
  if (['Shift', 'Control', 'Alt', 'AltGraph', 'Meta', 'CapsLock'].includes(e.key)) return 'nothing'
  if (e.key === 'Escape') return 'close'
  if (e.key === 'Enter' || (e.key === ' ' && tabbed)) {
    if (e.repeat || held || e.shiftKey) return 'nothing'
    return tabbed ? 'pass' : 'undo' // after Tab it presses the button Tab went to
  }
  if (e.key === 'Tab') return 'pass'
  // Still down from the shortcut itself, whose other keys came up first.
  return held || e.repeat ? 'nothing' : 'close'
}

/** What a screen reader hears when the card changes. */
export function announce(m: ReceiptsModel): string {
  const p = problem(m)
  if (p) return p
  if (m.working) return t('undo.working.' + m.working)
  if (m.report) return headline(m.report)
  const cut = m.interrupted[0]
  if (cut) return `${t('undo.cut.title')}. ${cut.request}`
  if (!m.receipt) return ''
  if (m.asking === 'shown') return `${askTitle(m.receipt)} ${m.receipt.request}. ${m.receipt.can_undo > 0 ? t('undo.ask.keys') : ''}`.trim()
  const can = m.receipt.can_undo > 0 ? ' ' + format('undo.can', { n: m.receipt.can_undo }) : ''
  return `${t('receipt.title')}. ${changes(m.receipt.lines.length)}.${can}`
}

/** Said before "Start again": what may be done twice. */
export function maybe(r: Receipt): string | null {
  const unclear = r.lines.filter((l) => l.state === 'unclear')
  if (!r.again || !unclear[0]) return null
  return format(unclear.length > 1 ? 'undo.again.maybe.more' : 'undo.again.maybe', { what: said(unclear[0].text, unclear[0].say), n: unclear.length - 1 })
}
