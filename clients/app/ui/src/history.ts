import type { HistoryEntry } from './types'

export function filterEntries(entries: HistoryEntry[], query: string): HistoryEntry[] {
  const q = query.trim().toLowerCase()
  return q ? entries.filter((e) => e.text.toLowerCase().includes(q)) : entries
}

export type DayGroup = 'today' | 'yesterday' | 'earlier'

export function dayGroup(ms: number, now: Date = new Date()): DayGroup {
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const diff = Math.round((day(now) - day(new Date(ms))) / 86_400_000)
  return diff <= 0 ? 'today' : diff === 1 ? 'yesterday' : 'earlier'
}

export function groupEntries(entries: HistoryEntry[], now: Date = new Date()): [DayGroup, HistoryEntry[]][] {
  const groups: Record<DayGroup, HistoryEntry[]> = { today: [], yesterday: [], earlier: [] }
  for (const e of entries) groups[dayGroup(e.started_ms, now)].push(e)
  return (['today', 'yesterday', 'earlier'] as const).filter((g) => groups[g].length).map((g) => [g, groups[g]])
}

export interface Day {
  /** Midnight, local time. */
  start: number
  done: number
  failed: number
  /** Stopped, or still running. */
  other: number
  total: number
}

/** The last seven days, today last, counted from the tasks kept on this computer. */
export function week(entries: HistoryEntry[], now: Date = new Date()): Day[] {
  const days = Array.from({ length: 7 }, (_, i): Day => ({
    start: new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6 + i).getTime(), done: 0, failed: 0, other: 0, total: 0,
  }))
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime()
  for (const e of entries) {
    if (e.started_ms >= end) continue
    const day = days.findLast((d) => e.started_ms >= d.start)
    if (!day) continue
    day[e.state === 'done' ? 'done' : e.state === 'failed' ? 'failed' : 'other']++
    day.total++
  }
  return days
}
