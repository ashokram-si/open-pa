import { gsap } from 'gsap'

// Movement for the app's own windows. It never carries meaning: every screen
// says the same in words with it off. The approval card is left still on
// purpose, so its buttons never move under the pointer.

// By the clock, not by frames: on a slow computer movement skips, it never lasts longer.
gsap.ticker.lagSmoothing(0)
gsap.config({ nullTargetWarn: false })

/** False with "reduce motion" on, and where nothing is drawn (tests). */
export function moves(): boolean {
  return typeof matchMedia === 'function' && !matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** Things arrive one after another. Always ends as the stylesheet has it. */
export function arrive(targets: Iterable<Element> | null | undefined, from: gsap.TweenVars = {}) {
  const list = [...(targets ?? [])]
  if (!list.length || !moves()) return
  gsap.from(list, { y: 10, opacity: 0, duration: 0.32, ease: 'power3.out', stagger: { amount: Math.min(0.3, list.length * 0.035) }, clearProps: 'all', overwrite: true, ...from })
}

/** Counts up to a number; `show` gets each step and always the number itself last. */
export function count(to: number, show: (n: number) => void): () => void {
  if (!moves() || to < 2) {
    show(to)
    return () => {}
  }
  const at = { n: 0 }
  const tween = gsap.to(at, { n: to, duration: 0.7, ease: 'power2.out', onUpdate: () => show(Math.round(at.n)), onComplete: () => show(to) })
  return () => tween.kill()
}

/** The button leans towards the pointer. Returns how to stop. */
export function lean(el: HTMLElement): () => void {
  if (!moves()) return () => {}
  const x = gsap.quickTo(el, 'x', { duration: 0.25, ease: 'power3' })
  const y = gsap.quickTo(el, 'y', { duration: 0.25, ease: 'power3' })
  const move = (e: PointerEvent) => {
    const b = el.getBoundingClientRect()
    x(Math.max(-4, Math.min(4, (e.clientX - b.left - b.width / 2) * 0.18)))
    y(Math.max(-4, Math.min(4, (e.clientY - b.top - b.height / 2) * 0.18)))
  }
  const back = () => {
    x(0)
    y(0)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerleave', back)
  return () => {
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerleave', back)
    gsap.killTweensOf(el)
  }
}

/** Bars rise from the floor. */
export function grow(bars: Iterable<Element> | null | undefined) {
  const list = [...(bars ?? [])]
  if (!list.length || !moves()) return
  gsap.from(list, { scaleY: 0, transformOrigin: '50% 100%', duration: 0.6, ease: 'back.out(1.5)', stagger: 0.05, clearProps: 'all' })
}
