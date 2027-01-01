import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  envDir: mode === 'e2e' ? false : undefined,
  plugins: [react(), tailwindcss()],
  server: {
    watch: { ignored: ['**/.cache/**'] },
    proxy: { '/api': mode === 'e2e' ? 'http://127.0.0.1:18080' : 'http://127.0.0.1:8000' },
  },
}))
