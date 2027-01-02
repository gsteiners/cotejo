/**
 * Gives to the program in the browser what the page asks of `/api/…`, so that the interface does not know the difference.
 *
 * It sees only the pages of the folder where it is, `/cotejo/`, with the bar at the end: beside it, in the same site, is `/cotejo-android/`, with what its user
 * keeps there. So it never deletes, nor even looks at, a cache that does not begin with `OURS`.
 */
const BASE = new URL('./', self.location.href).pathname;
const OURS = 'cotejo-demo-';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

/** The way to Python, which each page gives: the browser may end this worker at any time, and then it is asked for again. */
const ports = new Map();
const wanted = new Map();
const waiting = new Map();
let turn = 0;

self.addEventListener('message', (e) => {
  if (e.data.claim) return e.waitUntil(self.clients.claim()); // a page that was reloaded without us
  const port = e.ports[0];
  port.onmessage = ({ data }) => { waiting.get(data.id)?.(data); waiting.delete(data.id); };
  ports.set(e.source.id, port);
  wanted.get(e.source.id)?.forEach((go) => go(port));
  wanted.delete(e.source.id);
});

async function portOf(client) {
  if (ports.has(client)) return ports.get(client);
  const page = await self.clients.get(client);
  if (!page) throw new Error('Nobody asked');
  return new Promise((go) => {
    if (!wanted.has(client)) { wanted.set(client, []); page.postMessage({ wants: 'port' }); }
    wanted.get(client).push(go);
  });
}

async function answered({ clientId, request }) {
  const url = new URL(request.url);
  const port = await portOf(clientId);
  const body = request.method === 'GET' ? null : await request.arrayBuffer();
  const id = ++turn;
  const said = new Promise((go) => waiting.set(id, go));
  port.postMessage({ id, method: request.method, path: decodeURIComponent(url.pathname), query: url.search.slice(1), headers: [...request.headers], body }, body ? [body] : []);
  const { status, headers, body: answer } = await said;
  return new Response([204, 304].includes(status) ? null : answer, { status, headers });
}

/** What is heavy never changes under its address (`publish.py`), and GitHub Pages would have the browser ask about each file again after ten minutes. */
async function kept(request, mark) {
  const name = OURS + mark;
  const isNew = !(await caches.has(name));
  const cache = await caches.open(name);
  if (isNew) for (const other of await caches.keys()) if (other.startsWith(OURS) && other !== name) await caches.delete(other);
  const before = await cache.match(request.url);
  if (before) return before;
  const answer = await fetch(request.url);
  if (answer.status === 200) cache.put(request.url, answer.clone()).catch(() => {}); // with no room, it comes again the next time
  return answer;
}

self.addEventListener('fetch', (e) => {
  const { origin, pathname } = new URL(e.request.url);
  if (origin !== self.location.origin) return;
  if (pathname.startsWith('/api/')) return e.respondWith(answered(e));
  if (pathname === '/saved.html' || pathname === '/icon-192.png') return e.respondWith(fetch(BASE + pathname.slice(1))); // the interface asks for them where the program has them
  if (e.request.method !== 'GET' || !pathname.startsWith(BASE)) return;
  const mark = /^files\/([0-9a-f]+)\//.exec(pathname.slice(BASE.length))?.[1];
  if (mark) return e.respondWith(kept(e.request, mark));
  if (e.request.mode === 'navigate') e.respondWith(fetch(e.request.url, { cache: 'no-cache' })); // the page of before would look for files that are no longer there
});
