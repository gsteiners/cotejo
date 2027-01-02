import { existsSync, statSync } from 'node:fs';
import { join, normalize } from 'node:path';

/**
 * Serves the folder that `publish.py` made as GitHub Pages does: under `/cotejo/`, with what is text in gzip, to be kept for ten minutes, and with `/cotejo-android/`
 * in the same site. `bun prove/serve.ts <folder> [port]` opens it to be looked at.
 */
export function serve(folder: string, port = 0) {
  const asked: string[] = [];
  const server = Bun.serve({
    hostname: '127.0.0.1',
    port,
    idleTimeout: 120,
    async fetch(request) {
      const path = decodeURIComponent(new URL(request.url).pathname);
      asked.push(path);
      if (path === '/cotejo-android/') return new Response('<!doctype html><title>Leitor</title>', { headers: { 'content-type': 'text/html' } });
      const at = normalize(join(folder, path.replace(/^\/cotejo\//, '').replace(/^$|\/$/, 'index.html')));
      if (!path.startsWith('/cotejo/') || !at.startsWith(normalize(folder)) || !existsSync(at) || !statSync(at).isFile()) return new Response('404', { status: 404 });
      const file = Bun.file(at);
      const type = at.endsWith('.mjs') ? 'text/javascript' : file.type;
      const headers = { 'content-type': type, 'cache-control': 'max-age=600' };
      if (!/^text|json|wasm|javascript/.test(type)) return new Response(file, { headers });
      return new Response(Bun.gzipSync(await file.arrayBuffer()), { headers: { ...headers, 'content-encoding': 'gzip' } });
    },
  });
  return { address: `http://localhost:${server.port}`, asked, stop: () => server.stop(true) };
}

if (import.meta.main) console.log(`${serve(Bun.argv[2], Number(Bun.argv[3]) || 8790).address}/cotejo/`);
