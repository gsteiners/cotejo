/**
 * Cotejo itself, in Python, for all the pages that are open: a SharedWorker or, where there is none, a worker of each page. `publish.py` puts it beside what it
 * loads, and `scripts/demo/browser.py` is its other side.
 *
 * It says to the pages `{ step, done }` while it opens, `{ ready }`, `{ problem }`, and `{ again }` when somebody wants everything as it was. They send it
 * `{ open: language }`, `{ again: true }`, and a port by which the service worker asks.
 */
import { loadPyodide } from './py/pyodide.mjs';

const HERE = new URL('./', self.location.href).href;
const pages = new Set();
let last = null;
let opened = null;
let program = null;

function tell(said) {
  last = said;
  for (const page of pages) page.postMessage(said);
}

/** Brings everything at once, counting, and leaves it where Pyodide will find it. */
async function bring() {
  const list = await (await fetch(HERE + 'list.json')).json();
  const total = Object.values(list.files).reduce((all, n) => all + n, 0);
  let here = 0;
  let told = 0;
  const files = await Promise.all(Object.keys(list.files).map(async (name) => {
    const answer = await fetch(HERE + name);
    if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
    const keep = name.endsWith('.zip') && !name.startsWith('py/');
    const parts = [];
    for (const reader = answer.body.getReader(); ;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (keep) parts.push(value);
      here += value.length;
      if (here - told > total / 100) { told = here; tell({ step: 'bring', done: here / total }); }
    }
    return [name, keep && await new Blob(parts).arrayBuffer()];
  }));
  return { ...Object.fromEntries(files), packages: list.packages };
}

async function open(language) {
  tell({ step: 'bring', done: 0 });
  const files = await bring();
  tell({ step: 'python' });
  const py = await loadPyodide({ indexURL: HERE + 'py/' });
  await py.loadPackage(files.packages, { messageCallback: () => {} });
  tell({ step: 'program' });
  py.unpackArchive(files['code.zip'], 'zip', { extractDir: '/program' });
  py.unpackArchive(files['library.zip'], 'zip', { extractDir: '/acervo' });
  py.runPython('import sys; sys.path.insert(0, "/program"); import browser');
  program = py.pyimport('browser');
  program.begin(language);
  return async ({ method, path, query, headers, body }) => {
    const [asked, sent] = [py.toPy(headers), py.toPy(new Uint8Array(body ?? 0))];
    const said = await program.answer(method, path, query, asked, sent.tobytes());
    const [status, heads, bytes] = said.toJs({ dict_converter: Object.fromEntries });
    for (const proxy of [said, asked, sent]) proxy.destroy();
    return { status, headers: heads, body: bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) };
  };
}

async function ask({ id, ...request }, port) {
  let said;
  try {
    said = await (await opened)(request);
  } catch (e) {
    console.error(request.method, request.path, e);
    said = { status: 500, headers: { 'content-type': 'application/json' }, body: new TextEncoder().encode('{"detail": null}').buffer };
  }
  port.postMessage({ id, ...said }, [said.body]);
}

function hear({ data, ports: [port] }) {
  if (port) port.onmessage = (e) => ask(e.data, port);
  else if (data.again) { tell({ again: true }); self.close(); }
  else if (data.open && opened) opened.then(() => program.begin(data.open), () => {}); // a page in the other language: as in the program, the last one chosen is that of all
  else if (data.open) {
    opened = open(data.open);
    opened.then(() => tell({ ready: true }), (e) => { console.error(e); tell({ problem: String(e?.message ?? e).slice(-300) }); });
  }
}

function welcome(page) {
  page.onmessage = hear;
  pages.add(page);
  if (last) page.postMessage(last);
}
if ('onconnect' in self) self.onconnect = (e) => welcome(e.ports[0]);
else welcome(self);
