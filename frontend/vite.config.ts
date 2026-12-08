import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ command, mode }) => {
  const { VITE_API_URL: apiUrl } = loadEnv(mode, process.cwd())
  if (command === 'build' && process.env.RENDER === 'true' && !apiUrl) {
    throw new Error('Set VITE_API_URL to the public HTTPS backend URL in Render.')
  }
  if (command === 'build' && apiUrl) {
    const url = new URL(apiUrl)
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash ||
        !['', '/api'].includes(url.pathname.replace(/\/+$/, ''))) {
      throw new Error('VITE_API_URL must be an HTTPS backend origin, optionally ending in /api.')
    }
  }
  return {
    plugins: [react()],
    server: {
      port: 3000,
      proxy: { '/api': 'http://127.0.0.1:8000' },
    },
  }
})
