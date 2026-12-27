import { createReadStream, readFileSync, readdirSync } from 'node:fs'
import { type Plugin, defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

/**
 * The letters of the board, which Excalidraw would ask of a CDN: `EXCALIDRAW_ASSET_PATH` says that they are here. Those of Xiaolai, only for
 * Chinese and Japanese, are 13 MB: they are said to be of the computer, or an empty drawing would ask for all of them. And the CDN, which
 * would be asked for what is not here, is taken out.
 */
function boardFonts(): Plugin {
  const from = new URL('node_modules/@excalidraw/excalidraw/dist/prod/fonts/', import.meta.url)
  const at = 'excalidraw/fonts/'
  const files = readdirSync(from, { recursive: true, encoding: 'utf8' }).map((f) => f.replaceAll('\\', '/')).filter((f) => f.endsWith('.woff2'))
  const done = new Set<string>()
  return {
    name: 'board-fonts',
    transform(code, id) {
      if (!id.includes('@excalidraw/excalidraw/dist/')) return
      const ours = code.replace(/"\.\/fonts\/Xiaolai\/[^"]+\.woff2"/g, () => { done.add('Xiaolai'); return '"local:"' })
        .replace(/\b[\w$]+\.push\(new URL\([\w$]+, ?[\w$]+\.ASSETS_FALLBACK_URL\)\)/g, () => { done.add('CDN'); return '0' })
      return ours === code ? undefined : { code: ours, map: null }
    },
    generateBundle() {
      if (done.size < 2) this.error('Excalidraw no longer asks for its letters as it did: see boardFonts')
      for (const f of files) if (!f.startsWith('Xiaolai/')) this.emitFile({ type: 'asset', fileName: at + f, source: readFileSync(new URL(f, from)) })
    },
    configureServer(server) {
      server.middlewares.use(`/${at}`, (req, res, next) => {
        const file = files.find((f) => `/${f}` === req.url)
        if (file) createReadStream(new URL(file, from)).pipe(res)
        else next()
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), boardFonts()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
