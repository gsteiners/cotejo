import { fileURLToPath } from 'node:url'
import { type Plugin, defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const src = (name: string) => fileURLToPath(new URL(`src/${name}`, import.meta.url)).replaceAll('\\', '/')
/** What a map taken away as a page has in the place of what asks the program: see `src/saved/kept.ts`. */
const CHANGED = new Map([['api.ts', 'saved/api.ts'], ['route.ts', 'saved/route.ts'], ['App.tsx', 'saved/App.ts']].map(([from, to]) => [src(from), src(to)]))

/** Makes one page of all of it, `saved.html`, with places for what the program puts inside (`src/saved/write.ts`). */
function onePage(): Plugin {
  const done = new Set<string>()
  return {
    name: 'one-page',
    enforce: 'pre',
    async resolveId(name, from) {
      if (!from || !/(^|\/)(api|route|App)$/.test(name)) return
      const id = (await this.resolve(name, from, { skipSelf: true }))?.id
      const other = id && CHANGED.get(id)
      if (other) done.add(id)
      return other || undefined
    },
    // The letters go inside the page: only those of the languages that the books here are in, or it would have twice the size.
    transform(code, id) {
      if (!id.includes('@fontsource-variable/')) return
      return { code: code.replace(/@font-face\s*\{[^}]*\}/g, (face) => (/-latin(-ext)?-(opsz|wght)-/.test(face) ? face : '')), map: null }
    },
    generateBundle: {
      order: 'post',
      handler(_, bundle) {
        if (done.size < CHANGED.size) this.error('The page would ask the program for something: see CHANGED')
        const files = Object.values(bundle)
        const code = files.map((f) => (f.type === 'chunk' ? f.code : '')).join('')
        const style = files.map((f) => (f.type === 'asset' && f.fileName.endsWith('.css') ? String(f.source) : '')).join('')
        const others = files.filter((f) => f.type === 'asset' && !f.fileName.endsWith('.css'))
        if (!code || !style || others.length) this.error(`This should be one page: ${others.map((f) => f.fileName).join(', ') || 'something is missing'}`)
        // What would end the element, or begin a comment in it, inside the code.
        if (/<!--/.test(code) || /<\/style/i.test(style)) this.error('The code cannot go inside a page as it is')
        for (const name of Object.keys(bundle)) delete bundle[name]
        const source = `<!doctype html>
<html data-saved data-language="{{language}}" data-theme="{{theme}}" data-size="{{size}}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="Cotejo">
<title>{{title}}</title>
<style>${style}</style>
</head>
<body>
<div id="root"></div>
<script type="text/plain" id="kept">{{kept}}</script>
<script>${code.replace(/<\/(script)/gi, '<\\/$1')}</script>
</body>
</html>
`
        this.emitFile({ type: 'asset', fileName: 'saved.html', source })
      },
    },
  }
}

export default defineConfig({
  plugins: [onePage(), react(), tailwindcss()],
  publicDir: false,
  build: {
    emptyOutDir: false, // the program is there already
    assetsInlineLimit: () => true,
    cssCodeSplit: false,
    modulePreload: false,
    rollupOptions: { input: src('saved/main.tsx'), output: { format: 'iife', inlineDynamicImports: true } },
  },
})
