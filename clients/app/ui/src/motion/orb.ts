import { Color, IcosahedronGeometry, Mesh, PerspectiveCamera, Scene, ShaderMaterial, WebGLRenderer } from 'three'
import { gsap } from 'gsap'

// Open PA's orb: it breathes with the voice and takes the colour of what is
// happening. It draws only while something moves, then stops: an idle orb
// costs nothing.

export type Mood = 'idle' | 'listening' | 'running' | 'done' | 'failed'
/** colour a, colour b, how far the surface moves, how fast. */
const LOOK: Record<Mood, [string, string, number, number]> = {
  idle: ['#2f6fe4', '#9cc8ff', 0.1, 0.35],
  listening: ['#ef4444', '#ffb199', 0.16, 1.4],
  running: ['#f59e0b', '#ffe08a', 0.2, 1.1],
  done: ['#1fa35a', '#a7f3c4', 0.08, 0.4],
  failed: ['#b3261e', '#ff9d94', 0.06, 0.25],
}
const FPS = 30
/** How long it goes on moving after the last change. */
const SETTLE = 2500

const vertex = /* glsl */ `
uniform float time, wave, level;
varying vec3 vNormal2;
varying float vLift;
float lift(vec3 p) {
  return (sin(p.x * 3.1 + time * 1.7) + sin(p.y * 3.7 - time * 1.3) + sin(p.z * 2.9 + time * 1.1)
    + 0.5 * sin((p.x + p.y) * 6.0 + time * 2.6)) / 3.5;
}
void main() {
  vec3 n = normalize(position);
  float l = lift(n);
  vLift = l;
  vNormal2 = normalize(normalMatrix * normalize(n + 0.35 * wave * vec3(cos(n.x * 3.1 + time * 1.7), cos(n.y * 3.7 - time * 1.3), cos(n.z * 2.9 + time * 1.1))));
  gl_Position = projectionMatrix * modelViewMatrix * vec4(n * (1.0 + l * (wave + level * 0.3) + level * 0.1), 1.0);
}`
const fragment = /* glsl */ `
uniform vec3 a, b;
varying vec3 vNormal2;
varying float vLift;
void main() {
  float rim = pow(1.0 - max(dot(vNormal2, vec3(0.0, 0.0, 1.0)), 0.0), 2.0);
  float light = max(dot(vNormal2, normalize(vec3(-0.5, 0.8, 0.7))), 0.0);
  vec3 c = mix(a, b, clamp(0.25 + vLift * 0.5 + rim * 0.7, 0.0, 1.0));
  gl_FragColor = vec4(c * (0.55 + 0.6 * light) + b * pow(light, 18.0) * 0.6, 1.0);
  #include <colorspace_fragment>
}`

export interface Orb {
  mood(m: Mood): void
  level(v: number): void
  /** The pointer, -1 to 1 from the middle. */
  look(x: number, y: number): void
  /** Frames drawn so far (tests and the speed check). */
  frames(): number
  stop(): void
}

/** Null where WebGL is missing: the picture stays. */
export function makeOrb(canvas: HTMLCanvasElement, size: number, still: boolean): Orb | null {
  let renderer: WebGLRenderer
  try {
    renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' })
  } catch {
    return null
  }
  renderer.setPixelRatio(Math.min(2, globalThis.devicePixelRatio || 1))
  renderer.setSize(size, size, false)
  const scene = new Scene()
  const camera = new PerspectiveCamera(35, 1, 0.1, 10)
  camera.position.z = 4.1
  const u = { time: { value: 0 }, wave: { value: 0.1 }, level: { value: 0 }, a: { value: new Color(LOOK.idle[0]) }, b: { value: new Color(LOOK.idle[1]) } }
  const geometry = new IcosahedronGeometry(1, 24)
  const material = new ShaderMaterial({ uniforms: u, vertexShader: vertex, fragmentShader: fragment })
  const ball = new Mesh(geometry, material)
  scene.add(ball)

  const speed = { v: LOOK.idle[3] }
  let now: Mood = 'idle'
  let wanted = 0
  let frame = 0
  let last = 0
  let until = 0
  let drawn = 0
  let gone = false

  const paint = () => {
    drawn++
    renderer.render(scene, camera)
  }
  const busy = () => now === 'listening' || now === 'running'
  function tick(t: number) {
    frame = 0
    if (gone || document.hidden) return
    if (t - last >= 1000 / FPS - 2) {
      const dt = Math.min(0.1, (t - last) / 1000)
      last = t
      u.time.value += dt * speed.v * 2
      u.level.value += (wanted - u.level.value) * Math.min(1, dt * (wanted > u.level.value ? 18 : 6))
      paint()
    }
    if (busy() || t < until) frame = requestAnimationFrame(tick)
  }
  function wake() {
    if (gone) return
    if (still) return paint()
    until = performance.now() + SETTLE
    if (!frame && !document.hidden) frame = requestAnimationFrame(tick)
  }
  document.addEventListener('visibilitychange', wake)
  wake()

  return {
    mood(m) {
      now = m
      const [a, b, wave, v] = LOOK[m]
      if (m !== 'listening') wanted = 0
      const ca = new Color(a)
      const cb = new Color(b)
      if (still) {
        u.a.value.copy(ca)
        u.b.value.copy(cb)
        return paint()
      }
      const ease = { duration: 0.5, ease: 'power2.out', overwrite: 'auto' as const }
      gsap.to(u.a.value, { r: ca.r, g: ca.g, b: ca.b, ...ease })
      gsap.to(u.b.value, { r: cb.r, g: cb.g, b: cb.b, ...ease })
      gsap.to(u.wave, { value: wave, ...ease })
      gsap.to(speed, { v, ...ease })
      if (m === 'done') gsap.fromTo(ball.scale, { x: 0.8, y: 0.8, z: 0.8 }, { x: 1, y: 1, z: 1, duration: 0.9, ease: 'elastic.out(1, 0.45)' })
      wake()
    },
    level(v) {
      wanted = Math.max(0, Math.min(1, v))
    },
    look(x, y) {
      if (still) return
      gsap.to(ball.rotation, { x: y * 0.6, y: x * 0.8, duration: 0.6, ease: 'power3.out', overwrite: true })
      wake()
    },
    frames: () => drawn,
    stop() {
      gone = true
      if (frame) cancelAnimationFrame(frame)
      document.removeEventListener('visibilitychange', wake)
      gsap.killTweensOf([u.a.value, u.b.value, u.wave, speed, ball.scale, ball.rotation])
      geometry.dispose()
      material.dispose()
      renderer.dispose()
    },
  }
}
