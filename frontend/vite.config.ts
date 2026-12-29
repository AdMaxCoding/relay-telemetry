import { defineConfig } from 'vite'
export default defineConfig({
  server: {
    proxy: { '/v1': { target: 'http://127.0.0.1:8000', ws: true }, '/metrics': 'http://127.0.0.1:8000' },
  },
  build: { assetsInlineLimit: 65536 },
})
