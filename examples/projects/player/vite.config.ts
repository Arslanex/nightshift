import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { fakeBackend } from './dev/fake-backend'

export default defineConfig({
  plugins: [react(), fakeBackend(process.env.SAMPLE_VIDEO)],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  cacheDir: process.env.VITE_CACHE_DIR ?? 'node_modules/.vite',
})
