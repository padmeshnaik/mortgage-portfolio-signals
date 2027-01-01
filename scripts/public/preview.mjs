// Serve compiled assets with an API-first rewrite before Vite's SPA fallback.
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const api = process.env.MPS_TEST_API
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(api)) throw new Error('Expected disposable API')
const require = createRequire(resolve('package.json'))
const vite = await import(pathToFileURL(require.resolve('vite')).href)
process.env.VITE_PUBLIC_MODE = 'true'
const outDir = '.cache/public-build'
const config = { envDir: false, build: { outDir } }
await vite.build(config)
await vite.preview({
  ...config,
  preview: { host: '127.0.0.1', port: 15175, strictPort: true, proxy: { '/api': api } },
})
