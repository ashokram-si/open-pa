// Packs the overview page into one file for the Mac app, which has no other web
// page: `npm run overview`. The file names the sources it was made from, and
// tests/overview.spec.ts fails when they changed since.
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ui = join(dirname(fileURLToPath(import.meta.url)), '..')
export const OUT = join(ui, '../../../app/Resources/overview.html')

export function sources() {
  const files = [
    'package-lock.json', 'scripts/overview.mjs', 'src/style.css', 'src/i18n.ts', '../locales/en.json', '../locales/nl.json', '../locales/hi.json', '../locales/ta.json', 'src/motion/motion.ts', 'src/undo/words.ts',
    ...readdirSync(join(ui, 'src/overview')).filter((f) => f !== 'OverviewWindow.vue').map((f) => `src/overview/${f}`),
  ].sort()
  const h = createHash('sha256')
  for (const f of files) h.update(f + '\n' + readFileSync(join(ui, f), 'utf8').replaceAll('\r\n', '\n'))
  return h.digest('hex')
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { build } = await import('vite')
  const { default: vue } = await import('@vitejs/plugin-vue')
  const made = await build({
    root: ui,
    configFile: false,
    logLevel: 'warn',
    plugins: [vue()],
    build: {
      target: 'es2022',
      write: false,
      cssCodeSplit: false,
      modulePreload: false,
      rollupOptions: { input: join(ui, 'src/overview/mac.ts'), output: { format: 'iife', codeSplitting: false }, transform: { define: { 'import.meta': '{}' } } },
    },
  })
  const parts = (Array.isArray(made) ? made : [made]).flatMap((m) => m.output)
  const js = parts.filter((p) => p.type === 'chunk').map((p) => p.code).join('\n').replaceAll('</script', '<\\/script')
  const css = parts.filter((p) => p.fileName.endsWith('.css')).map((p) => p.source).join('\n')
  writeFileSync(
    OUT,
    `<!doctype html>
<!-- Made by clients/app/ui/scripts/overview.mjs. Do not edit. Sources: ${sources()} -->
<html lang="en"><head><meta charset="utf-8"><title>Open PA</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<style>${css}</style></head><body><div id="app"></div><script>${js}</script></body></html>
`,
  )
}
