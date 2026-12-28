import type { Cost } from '../types'

/** What Open PA did, counted from the undo history on this computer. */
export interface TapeLine {
  at: number
  text: string
  state: 'done' | 'undone' | 'not done' | 'unclear'
  can_undo: boolean
}
export interface Overview {
  /** Seconds since 1970. */
  now: number
  keep_days: number
  /** Oldest first, today last. `start`: midnight here. */
  days: { start: number; made: number; undone: number }[]
  /** Changes made in each hour of the day. */
  hours: number[]
  made: number
  undone: number
  can_undo: number
  approved: number
  tasks: number
  /** Tasks after which nothing had gone to an AI service. */
  local_tasks: number
  sent: Record<string, number>
  /** Tasks whose sending was not counted: they were cut off. */
  uncounted: number
  /** Only as the AI services said it. */
  cost: Cost
  apps: { name: string; made: number }[]
  /** Newest first. */
  tape: TapeLine[]
}
