import { defineConfig } from 'vite'
export default defineConfig({
  base: './',
  worker: { format: 'es' },
  build: { target: 'es2022', assetsInlineLimit: 0, outDir: '../dist/GhostLens', emptyOutDir: true },
  optimizeDeps: { exclude: ['@contentauth/c2pa-web', 'onnxruntime-web'] },
})
