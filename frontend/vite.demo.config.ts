import { fileURLToPath } from 'node:url'
import { type Plugin, defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const at = (name: string) => fileURLToPath(new URL(name, import.meta.url)).replaceAll('\\', '/')
/** What the demonstration has in the place of what needs the computer of who uses the program. All the rest of the interface is the same. */
const CHANGED = new Map(Object.entries({
  'components/SettingsDialog.tsx': 'Settings.tsx',
  'components/ImportDialog.tsx': 'Installed.tsx',
  'views/Zotero.tsx': 'Installed.tsx',
  'views/Maxqda.tsx': 'Installed.tsx',
  'views/Tablet.tsx': 'Installed.tsx', // only the screen: the library has pieces of it in the panel of each work
  'board/Canvas.tsx': 'Nothing.tsx',
}).map(([from, to]) => [at(`src/${from}`), at(`demo/${to}`)]))

function changed(): Plugin {
  const done = new Set<string>()
  return {
    name: 'demo-changed',
    enforce: 'pre',
    async resolveId(name, from) {
      if (!from || from.replaceAll('\\', '/').includes('/demo/') || !/(SettingsDialog|ImportDialog|Zotero|Maxqda|Tablet|Canvas)$/.test(name)) return
      if (name.endsWith('/Tablet') && !from.endsWith('/App.tsx')) return
      const id = (await this.resolve(name, from, { skipSelf: true }))?.id
      const other = id && CHANGED.get(id)
      if (other) done.add(id)
      return other || undefined
    },
    generateBundle(_, bundle) {
      if (done.size < CHANGED.size) this.error('The demonstration would have a screen that needs the computer: see CHANGED')
      if (Object.values(bundle).some((f) => f.type === 'chunk' && f.code.includes('localStorage'))) this.error('Something would be kept beside what the reader of the tablet keeps: see `demo/kept.ts`')
    },
  }
}

/** Cotejo in the browser (`demo/`), for GitHub Pages: `bun run demo`. `scripts/demo/publish.py` puts the program beside it. */
export default defineConfig({
  root: at('demo'),
  base: './',
  plugins: [changed(), react(), tailwindcss()],
  define: { localStorage: 'demoKept' },
  build: { outDir: at('dist-demo'), emptyOutDir: true },
})
