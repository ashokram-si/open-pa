/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  // The locale files live one folder up: the Rust side compiles the same ones in.
  server: { port: 5173, strictPort: true, fs: { allow: ['..'] } },
  build: {
    target: 'es2022',
    sourcemap: false,
    // Four windows: the popover, the click-through overlay, the confirm pill and the receipt.
    rollupOptions: { input: { main: 'index.html', overlay: 'overlay.html', pill: 'pill.html', receipt: 'receipt.html' } },
  },
  test: { environment: 'jsdom', include: ['tests/**/*.spec.ts'] },
})
