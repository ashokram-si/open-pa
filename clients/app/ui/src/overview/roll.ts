import {
  AmbientLight, BufferAttribute, BufferGeometry, CanvasTexture, CircleGeometry, CylinderGeometry, DirectionalLight, DoubleSide, FrontSide, Group, LinearFilter,
  Mesh, MeshBasicMaterial, MeshLambertMaterial, PerspectiveCamera, Raycaster, Scene, SRGBColorSpace, Vector2, WebGLRenderer, type Texture,
} from 'three'
import { gsap } from 'gsap'
import type { TapeLine } from './types'

// The receipt roll. One long strip: it winds round the roll, runs down and
// curls at the end. The print moves along the strip, so dragging it winds the
// paper back through what Open PA did. It draws only when something changed.

const WIDE = 2.5
const RADIUS = 0.82
const STEPS = 220
const ROW = 74
const PX = 1024
/** How many pixels of print go into one unit of strip. */
const PER = PX / WIDE
const INK = '#17150f'
const RED = '#c4121f'
const PAPER = '#fffdf6'

export interface Words {
  head: string
  span: string
  undone: string
  empty: string
}

/** Points along the strip, from behind the roll to the curl: [y, z, ny, nz], evenly spaced. */
function track(): { at: [number, number][]; length: number; front: number } {
  const raw: [number, number][] = []
  // Round the roll, over the top, and off at the front.
  for (let a = -Math.PI * 1.05; a <= 0; a += 0.03) raw.push([Math.sin(-a) * RADIUS, Math.cos(a) * RADIUS])
  const free = 4.1
  for (let i = 1; i <= 90; i++) {
    const t = i / 90
    raw.push([-t * free, RADIUS + 0.16 * Math.sin(t * Math.PI * 0.9) - 0.1 * t])
  }
  // The end curls towards you.
  const [y0, z0] = raw[raw.length - 1]!
  for (let i = 1; i <= 40; i++) {
    const a = (i / 40) * Math.PI * 0.8
    const r = 0.36
    raw.push([y0 - Math.sin(a) * r, z0 + (1 - Math.cos(a)) * r])
  }
  const run = [0]
  for (let i = 1; i < raw.length; i++) run.push(run[i - 1]! + Math.hypot(raw[i]![0] - raw[i - 1]![0], raw[i]![1] - raw[i - 1]![1]))
  const length = run[run.length - 1]!
  const at: [number, number][] = []
  let k = 0
  for (let i = 0; i <= STEPS; i++) {
    const d = (i / STEPS) * length
    while (k < run.length - 2 && run[k + 1]! < d) k++
    const f = (d - run[k]!) / Math.max(1e-6, run[k + 1]! - run[k]!)
    at.push([raw[k]![0] + (raw[k + 1]![0] - raw[k]![0]) * f, raw[k]![1] + (raw[k + 1]![1] - raw[k]![1]) * f])
  }
  return { at, length, front: RADIUS * Math.PI * 0.62 }
}

function ribbon(at: [number, number][]) {
  const pos = new Float32Array((STEPS + 1) * 6)
  const uv = new Float32Array((STEPS + 1) * 4)
  const index: number[] = []
  at.forEach(([y, z], i) => {
    pos.set([-WIDE / 2, y, z, WIDE / 2, y, z], i * 6)
    uv.set([0, i / STEPS, 1, i / STEPS], i * 4)
    if (i < STEPS) index.push(i * 2, i * 2 + 2, i * 2 + 1, i * 2 + 1, i * 2 + 2, i * 2 + 3)
  })
  const g = new BufferGeometry()
  g.setAttribute('position', new BufferAttribute(pos, 3))
  g.setAttribute('uv', new BufferAttribute(uv, 2))
  g.setIndex(index)
  g.computeVertexNormals()
  return g
}

const canvas2d = (w: number, h: number) => {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  return c
}

function fit(g: CanvasRenderingContext2D, text: string, wide: number): string {
  if (g.measureText(text).width <= wide) return text
  let n = text.length
  while (n > 1 && g.measureText(text.slice(0, n) + '…').width > wide) n--
  return text.slice(0, n).trimEnd() + '…'
}

/** The undo arrow of Open PA's mark, 34 wide. */
function arrow(g: CanvasRenderingContext2D, x: number, y: number) {
  g.save()
  g.translate(x - 26, y - 22)
  g.scale(3.4, 3.4)
  g.lineWidth = 2
  g.strokeStyle = g.fillStyle = INK
  g.beginPath()
  g.moveTo(12, 11)
  g.lineTo(15.25, 11)
  g.arc(15.25, 14, 3, -Math.PI / 2, Math.PI / 2)
  g.lineTo(10.5, 17)
  g.stroke()
  g.beginPath()
  g.moveTo(8.6, 11)
  g.lineTo(12.4, 7.9)
  g.lineTo(12.4, 14.1)
  g.fill()
  g.restore()
}

export interface Roll {
  print(lines: TapeLine[], words: Words, locale: string): void
  /** Turns the paper by so many lines. */
  wind(lines: number): void
  dispose(): void
}

export function makeRoll(canvas: HTMLCanvasElement, still: boolean, hovered: (line: number | null) => void): Roll | null {
  let renderer: WebGLRenderer
  try {
    renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' })
  } catch {
    return null
  }
  const scene = new Scene()
  const camera = new PerspectiveCamera(26, 1, 0.1, 60)
  const body = new Group()
  scene.add(body)
  scene.add(new AmbientLight(0xffffff, 2.1))
  const sun = new DirectionalLight(0xffffff, 1.5)
  sun.position.set(-3, 5, 7)
  scene.add(sun)

  const { at, length, front } = track()
  const VIEW = Math.round(length * PER)
  const view = canvas2d(PX, VIEW)
  const paper = view.getContext('2d')!
  const texture = new CanvasTexture(view)
  texture.colorSpace = SRGBColorSpace
  texture.flipY = false
  texture.generateMipmaps = true
  texture.anisotropy = renderer.capabilities.getMaxAnisotropy()
  texture.magFilter = LinearFilter

  const strip = ribbon(at)
  const face = new Mesh(strip, new MeshLambertMaterial({ map: texture, side: FrontSide, alphaTest: 0.5 }))
  const back = new Mesh(strip, new MeshLambertMaterial({ color: '#efe9d6', side: DoubleSide, alphaMap: null }))
  back.position.z = -0.006
  back.scale.y = 0.998
  body.add(face, back)
  // A flat, printed shadow, not a soft one.
  const shade = new Mesh(strip, new MeshBasicMaterial({ color: INK, transparent: true, opacity: 0.16, side: DoubleSide, depthWrite: false }))
  shade.position.set(-0.08, -0.22, -0.95)
  body.add(shade)

  const drum = new Mesh(new CylinderGeometry(RADIUS - 0.015, RADIUS - 0.015, WIDE - 0.01, 72, 1, true), new MeshLambertMaterial({ color: PAPER }))
  drum.rotation.z = Math.PI / 2
  body.add(drum)
  const ends = ring()
  for (const side of [-1, 1]) {
    const end = new Mesh(new CircleGeometry(RADIUS - 0.012, 72), new MeshLambertMaterial({ map: ends }))
    end.position.x = (side * WIDE) / 2
    end.rotation.y = (side * Math.PI) / 2
    end.name = 'end'
    body.add(end)
  }
  body.rotation.set(0.1, -0.42, 0)
  body.position.set(0, 1.75, 0)

  /** The whole print, longer than the strip. */
  let tape = canvas2d(PX, 8)
  let rows: number[] = []
  let count = 0
  let struck = new Set<string>()
  const at0 = { shift: 0, x: 0.1, y: -0.42 }
  let hover: number | null = null
  let most = 0
  let frame = 0
  let gone = false

  function ring(): Texture {
    const c = canvas2d(512, 512)
    const g = c.getContext('2d')!
    g.fillStyle = PAPER
    g.fillRect(0, 0, 512, 512)
    g.strokeStyle = 'rgb(23 21 15 / 0.22)'
    g.lineWidth = 1.6
    g.beginPath()
    for (let a = 0; a < 26 * 2 * Math.PI; a += 0.05) {
      const r = 96 + (a / (26 * 2 * Math.PI)) * 158
      g.lineTo(256 + Math.cos(a) * r, 256 + Math.sin(a) * r)
    }
    g.stroke()
    g.fillStyle = INK
    g.beginPath()
    g.arc(256, 256, 88, 0, 7)
    g.fill()
    g.fillStyle = '#ffd02e'
    g.beginPath()
    g.arc(256, 256, 62, 0, 7)
    g.fill()
    const t = new CanvasTexture(c)
    t.colorSpace = SRGBColorSpace
    return t
  }

  function compose() {
    // Newest print leaves the roll at the front; older lines hang below it.
    const top = Math.round(front * PER)
    paper.globalCompositeOperation = 'source-over'
    paper.fillStyle = PAPER
    paper.fillRect(0, 0, PX, VIEW)
    paper.drawImage(tape, 0, top - at0.shift)
    if (hover !== null && rows[hover] !== undefined) {
      paper.globalCompositeOperation = 'multiply'
      paper.fillStyle = '#ffd02e'
      paper.fillRect(36, top - at0.shift + rows[hover]! - 8, PX - 72, ROW - 2)
      paper.globalCompositeOperation = 'source-over'
    }
    texture.needsUpdate = true
  }
  function draw() {
    frame = 0
    if (gone || document.hidden) return
    body.rotation.x = at0.x
    body.rotation.y = at0.y
    for (const m of body.children) if (m.name === 'end') m.rotation.z = -at0.shift / PER / RADIUS
    renderer.render(scene, camera)
  }
  const later = () => {
    if (!frame && !gone) frame = requestAnimationFrame(draw)
  }
  const moved = () => {
    compose()
    later()
  }

  function size() {
    const b = canvas.getBoundingClientRect()
    if (!b.width || !b.height) return
    renderer.setPixelRatio(Math.min(2, globalThis.devicePixelRatio || 1))
    renderer.setSize(b.width, b.height, false)
    camera.aspect = b.width / b.height
    // All of the roll and the strip, whatever the shape of the window.
    camera.position.z = Math.max(13.6, 8.2 / camera.aspect)
    camera.updateProjectionMatrix()
    later()
  }
  const watcher = new ResizeObserver(size)
  watcher.observe(canvas)

  // -- the hand
  let held: { y: number; shift: number; last: number; speed: number; t: number } | null = null
  const limit = (v: number) => Math.max(0, Math.min(most, v))
  function to(shift: number, duration = 0.7, ease = 'power3.out') {
    const end = limit(shift)
    if (still) {
      at0.shift = end
      return moved()
    }
    gsap.to(at0, { shift: end, duration, ease, overwrite: 'auto', onUpdate: moved })
  }
  const ray = new Raycaster()
  function over(e: PointerEvent) {
    const b = canvas.getBoundingClientRect()
    const p = new Vector2(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2)
    ray.setFromCamera(p, camera)
    const hit = ray.intersectObject(face)[0]
    let line: number | null = null
    if (hit?.uv) {
      const y = hit.uv.y * VIEW - Math.round(front * PER) + at0.shift
      const i = rows.findIndex((r) => y >= r - 10 && y < r - 10 + ROW)
      line = i >= 0 ? i : null
    }
    if (line !== hover) {
      hover = line
      hovered(line)
      moved()
    }
    if (!still && !held) gsap.to(at0, { x: 0.1 + p.y * -0.06, y: -0.42 + p.x * 0.2, duration: 0.9, ease: 'power3.out', overwrite: 'auto', onUpdate: later })
  }
  function down(e: PointerEvent) {
    gsap.killTweensOf(at0, 'shift')
    canvas.setPointerCapture(e.pointerId)
    held = { y: e.clientY, shift: at0.shift, last: e.clientY, speed: 0, t: e.timeStamp }
  }
  const scale = () => (VIEW * 1.35) / Math.max(1, canvas.clientHeight)
  function drag(e: PointerEvent) {
    if (!held) return over(e)
    // The paper follows the hand: down pulls older lines away, up brings them.
    held.speed = 0.6 * held.speed + (0.4 * (held.last - e.clientY)) / Math.max(1, e.timeStamp - held.t)
    held.last = e.clientY
    held.t = e.timeStamp
    at0.shift = limit(held.shift + (held.y - e.clientY) * scale())
    moved()
  }
  function up() {
    if (!held) return
    const throwing = held.speed * scale() * 320
    held = null
    if (Math.abs(throwing) > 20) to(at0.shift + throwing, 1.1)
  }
  function wheel(e: WheelEvent) {
    e.preventDefault()
    to(at0.shift + e.deltaY * 1.6, 0.35)
  }
  const leave = () => {
    if (hover === null) return
    hover = null
    hovered(null)
    moved()
  }
  canvas.addEventListener('pointerdown', down)
  canvas.addEventListener('pointermove', drag)
  canvas.addEventListener('pointerup', up)
  canvas.addEventListener('pointercancel', up)
  canvas.addEventListener('pointerleave', leave)
  canvas.addEventListener('wheel', wheel, { passive: false })
  document.addEventListener('visibilitychange', later)

  function ink(lines: TapeLine[], words: Words, locale: string) {
    const head = 250
    const next = canvas2d(PX, head + Math.max(1, lines.length) * ROW + 200)
    const g = next.getContext('2d')!
    g.fillStyle = PAPER
    g.fillRect(0, 0, PX, next.height)
    g.fillStyle = INK
    g.textBaseline = 'top'
    const mono = (px: number, weight = 500) => `${weight} ${px}px ui-monospace, "SF Mono", Consolas, monospace`
    g.font = mono(62, 800)
    g.fillText(words.head, 48, 52)
    g.font = mono(33)
    g.fillText(words.span, 48, 130)
    const rule = (y: number) => {
      for (let x = 48; x < PX - 48; x += 15) g.fillRect(x, y, 7, 4)
    }
    rule(200)
    rows = []
    let day = ''
    lines.forEach((l, i) => {
      const y = head + i * ROW
      rows.push(y)
      const when = new Date(l.at * 1000)
      const d = when.toLocaleDateString(locale, { day: '2-digit', month: 'short' })
      g.font = mono(29)
      g.fillStyle = 'rgb(23 21 15 / 0.62)'
      g.fillText(d === day ? when.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', hour12: false }) : d, 48, y + 14)
      day = d
      g.fillStyle = l.state === 'undone' ? RED : INK
      g.font = mono(32, 600)
      const note = l.state === 'undone' ? words.undone : ''
      const room = PX - 48 - 190 - 48 - (note ? 132 : l.can_undo ? 56 : 0)
      const said = fit(g, l.text, room)
      g.fillText(said, 190, y + 10)
      if (l.state === 'undone') g.fillRect(186, y + 26, g.measureText(said).width + 8, 5)
      if (note) {
        g.font = mono(28, 700)
        g.textAlign = 'right'
        g.fillText(note, PX - 48, y + 14)
        g.textAlign = 'left'
      } else if (l.can_undo) arrow(g, PX - 84, y + 6)
    })
    if (!lines.length) {
      g.font = mono(36, 600)
      g.fillText(words.empty, 48, head)
    }
    rule(head + Math.max(1, lines.length) * ROW + 24)
    tape = next
    most = Math.max(0, next.height - (length - front) * PER * 0.72)
  }

  size()
  return {
    print(lines, words, locale) {
      const more = count ? Math.max(0, lines.length - count) : 0
      const first = !count
      count = lines.length
      const gone = lines.filter((l) => l.state === 'undone').map((l) => `${l.at} ${l.text}`)
      const undone = first ? -1 : lines.findIndex((l) => l.state === 'undone' && !struck.has(`${l.at} ${l.text}`))
      struck = new Set(gone)
      ink(lines, words, locale)
      if (still) {
        at0.shift = 0
        return moved()
      }
      if (first) {
        // The printer runs: in steps, as a printer does.
        at0.shift = (length - front) * PER
        most = Math.max(most, at0.shift)
        gsap.to(at0, { shift: 0, duration: 1.9, ease: 'steps(34)', onUpdate: moved, onComplete: () => void (most = Math.max(0, tape.height - (length - front) * PER * 0.72)) })
      } else if (more) {
        at0.shift = more * ROW
        gsap.to(at0, { shift: 0, duration: 0.25 + more * 0.12, ease: `steps(${Math.min(40, more * 4)})`, overwrite: 'auto', onUpdate: moved })
      } else if (undone >= 0) {
        // Undo: the paper winds back to the line, which is struck out, and returns.
        const there = limit(Math.max(1.5, undone - 2) * ROW)
        gsap.timeline({ onUpdate: moved }).to(at0, { shift: there, duration: 0.5, ease: 'power3.inOut' }).to(at0, { shift: 0, duration: 0.6, ease: 'steps(14)' }, '+=1.1')
      }
      moved()
    },
    wind: (n) => to(at0.shift + n * ROW, 0.3),
    dispose() {
      gone = true
      if (frame) cancelAnimationFrame(frame)
      watcher.disconnect()
      gsap.killTweensOf(at0)
      document.removeEventListener('visibilitychange', later)
      scene.traverse((o) => {
        if (o instanceof Mesh) {
          o.geometry.dispose()
          ;(o.material as MeshBasicMaterial).dispose()
        }
      })
      texture.dispose()
      ends.dispose()
      renderer.dispose()
    },
  }
}
