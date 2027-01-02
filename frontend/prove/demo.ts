/**
 * Opens the folder that `publish.py` made, as whoever visits it would, and does what they would do: `bun prove/demo.ts <folder> [folder for the pictures]`.
 * It is what tells that the libraries of Pyodide, which are not of the same versions as ours, still serve. It exits with 1 when something is not as it should be.
 */
import { join } from 'node:path';
import { Browser, type Tab } from './browser';
import { serve } from './serve';

const [folder, pictures] = Bun.argv.slice(2);
const site = serve(folder);
const HERE = `${site.address}/cotejo/`;
const OPEN = `document.documentElement.dataset.open !== undefined && document.getElementById('root').innerText.length > 200`;
/** What the program refuses is a mistake to the console of the browser, and the reader of the tablet is not really there. */
const EXPECTED = /status of 409|favicon/;

let failed = 0;
async function step(what: string, work: () => Promise<unknown>) {
  const began = performance.now();
  try {
    const said = await work();
    console.log(`ok    ${what}${said === undefined ? '' : `: ${said}`}  (${((performance.now() - began) / 1000).toFixed(1)} s)`);
  } catch (e) {
    failed += 1;
    console.log(`WRONG ${what}: ${(e as Error).message}`);
  }
}
function same(what: string, got: unknown, wanted: unknown) {
  if (JSON.stringify(got) !== JSON.stringify(wanted)) throw new Error(`${what}: ${JSON.stringify(got)}, and not ${JSON.stringify(wanted)}`);
}
/** As the interface asks: with no difference from the installed program. */
const ask = (tab: Tab, method: string, path: string, body?: unknown) => tab.run<{ status: number; said: any }>(
  `const r = await fetch(${JSON.stringify(path)}, { method: '${method}', ${body === undefined ? '' : `headers: { 'content-type': 'application/json' }, body: ${JSON.stringify(JSON.stringify(body))}`} }); return { status: r.status, said: await r.json() }`);
const title = `document.querySelector('aside h2, aside h3')?.textContent`;

/** What the reader for Android keeps in the same site, which nobody may touch. */
const LEAVE = `localStorage.setItem('stacks-leitor.chave', 'dela'); localStorage.setItem('cotejo.tema', 'gruvbox');
  await (await caches.open('stacks-leitor-v1')).put('/cotejo-android/x', new Response('dele'));
  await new Promise((go, no) => { const r = indexedDB.open('stacks-leitor', 1); r.onupgradeneeded = () => r.result.createObjectStore('changes').put('destaque', 1); r.onsuccess = () => { r.result.close(); go(); }; r.onerror = no; });`;
const LEFT = `const db = await new Promise((go, no) => { const r = indexedDB.open('stacks-leitor'); r.onsuccess = () => go(r.result); r.onerror = no; });
  const kept = await new Promise((go) => { const r = db.transaction('changes').objectStore('changes').get(1); r.onsuccess = () => go(r.result); }); db.close();
  return { local: Object.fromEntries(Object.entries(localStorage).sort()), caches: (await caches.keys()).filter((k) => !k.startsWith('cotejo-demo-')), databases: (await indexedDB.databases()).map((d) => d.name), kept,
    cached: await (await (await caches.open('stacks-leitor-v1')).match('/cotejo-android/x')).text(), workers: (await navigator.serviceWorker.getRegistrations()).map((r) => r.scope) };`;

const browser = await Browser.open('pt-BR');
try {
  const reader = await browser.tab(`${site.address}/cotejo-android/`);
  await reader.until('the other page', `document.title === 'Leitor'`);
  await reader.run(LEAVE);

  const tab = await browser.tab(HERE);
  await step('it opens in a work, with a citation to correct', async () => {
    await tab.until('the program', OPEN, 90);
    await tab.until('the citation', `${title} === 'Cartazes Pintassilgo'`);
    await tab.until('the page', `[...document.images].some((i) => i.src.includes('/image?') && i.naturalWidth >= 900)`);
  });
  if (pictures) await tab.picture(join(pictures, 'opened.png'));
  await step('a citation is corrected', async () => {
    await tab.press('Corrigir');
    await tab.type('#autor', 'Hugo Pintassilgo');
    await tab.press('Salvar');
    await tab.until('the new author', `${title} === 'Hugo Pintassilgo'`);
  });
  const second = await browser.tab(`${HERE}${await tab.run<string>('return location.hash')}`);
  await step('another tab has the same program', () => second.until('what was corrected in the first', `${title} === 'Hugo Pintassilgo'`, 30).then(() => undefined));
  await tab.front();
  await step('the correction is undone', async () => {
    await tab.run(`[...document.querySelectorAll('button')].find((b) => b.getAttribute('aria-label')?.startsWith('Desfazer '))?.click()`);
    await tab.until('the author of before', `${title} === 'Cartazes Pintassilgo'`);
  });
  await step('a highlight has a code, and nothing waits for Zotero', async () => {
    const { said: work } = await ask(tab, 'GET', '/api/works/16');
    const made = await ask(tab, 'POST', `/api/documents/${work.citations[0].document_id}/highlights`, { start: [3, 60], end: [3, 160], kind: 'highlight', color: '#ffd400', codes: ['palco/bastidor'] });
    same('status', made.status, 200);
    await tab.run(`location.hash = '#/codigos'; location.reload()`);
    await tab.until('the program', OPEN, 60);
    await tab.until('the new code', `document.body.innerText.includes('bastidor')`);
    same('waiting', (await ask(tab, 'GET', '/api/highlight-queue')).said.waiting, 0);
  });
  await step('the library is searched', async () => {
    await tab.run(`location.hash = '#/biblioteca'`);
    await tab.type('#busca', 'bilheteria');
    await tab.until('only some works', `/Cartazes e bilheterias/.test(document.querySelector('main').innerText) && !/Strolling Companies/.test(document.querySelector('main').innerText)`);
  });
  await step('a map is drawn, and taken away as a page', async () => {
    await tab.run(`location.hash = '#/mapas'`);
    await tab.until('the circles', `document.querySelectorAll('main svg [data-work]').length >= 15`);
    same('saved.html', await tab.run(`return (await (await fetch('/saved.html')).text()).includes('id="kept"')`), true);
  });
  await step('a crop is cut from its page', () => tab.run(`
    const marks = (await (await fetch('/api/works/11/highlights')).json()).items, crop = marks.find((h) => h.kind === 'image');
    const i = new Image(); i.src = '/api/highlights/' + crop.id + '/image?width=600'; await i.decode(); return i.naturalWidth + ' × ' + i.naturalHeight;`));
  await step('a chapter is reviewed', async () => {
    same('of the chapters', (await ask(tab, 'GET', '/api/dissertation')).said.chapters?.length, 3);
  });
  await step('every map and list answers', async () => {
    const wrong = await tab.run<string[]>(`const out = []; for (const p of ['/api/maps/network', '/api/maps/filters', '/api/universe', '/api/currents', '/api/codes', '/api/maps/sources', '/api/ask/choices', '/api/maps/coupling', '/api/hypotheses', '/api/vocabulary', '/api/excerpts?work_id=16', '/api/dissertation/score', '/api/dissertation/support', '/api/dissertation/goals/paragraphs', '/api/works/16/obsidian', '/api/program/update'])
      { const r = await fetch(p); if (r.status >= 500) out.push(p + ' ' + r.status); } return out;`);
    same('failed', wrong, []);
  });
  await step('what needs the computer is refused, in words that say so', async () => {
    for (const [method, path] of [['POST', '/api/zotero/sync'], ['POST', '/api/works/11/ocr'], ['POST', '/api/program/folder'], ['POST', '/api/ai/start']]) {
      const { status, said } = await ask(tab, method, path, {});
      same(path, [status, /programa instalado/.test(said.detail)], [409, true]);
    }
    same('a key', (await ask(tab, 'POST', '/api/settings', { deepl_key: 'x' })).status, 409);
    await tab.run(`location.hash = '#/biblioteca/zotero'`);
    await tab.until('the way to install it', `document.querySelector('main').innerText.includes('Isto só funciona no programa instalado')`);
  });
  await step('it goes to English, and another tab keeps what was done', async () => {
    await tab.run(`location.hash = '#/codigos'`);
    await tab.press('Configurações');
    await tab.run(`const s = document.querySelector('dialog select'); s.value = 'en'; s.dispatchEvent(new Event('change', { bubbles: true }))`);
    await tab.press('Salvar', 'dialog');
    await tab.until('the interface in English', `${OPEN} && document.documentElement.lang === 'en' && /Library/.test(document.body.innerText)`, 60);
    await tab.until('the code made before', `document.body.innerText.includes('bastidor')`);
  });
  if (pictures) await tab.picture(join(pictures, 'english.png'));
  await step('everything goes back to the beginning, in every tab', async () => {
    await tab.press('Start again');
    await tab.press('Start again', 'dialog');
    await tab.until('the program', `${OPEN} && !location.hash.includes('codigos')`, 60);
    await second.until('the other tab', OPEN, 60);
    same('the code', JSON.stringify((await ask(tab, 'GET', '/api/codes')).said).includes('bastidor'), false);
  });
  await step('what the reader of the tablet keeps is as it was', async () => {
    same('kept', await reader.run(LEFT), {
      local: { 'cotejo.tema': 'gruvbox', 'stacks-leitor.chave': 'dela' }, caches: ['stacks-leitor-v1'], databases: ['stacks-leitor'], kept: 'destaque', cached: 'dele', workers: [HERE],
    });
  });
  await step('a second visit brings nothing that is heavy', async () => {
    const before = site.asked.length;
    await second.close(); // and with them the program that they had
    await tab.close();
    const again = await browser.tab(HERE);
    await again.until('the program', OPEN, 60);
    same('asked', site.asked.slice(before).filter((p) => p.includes('/files/') && !p.includes('/pages/')), []);
  });
  await step('nothing went wrong on the way', async () => same('the consoles', [...tab.wrong, ...second.wrong].filter((w) => !EXPECTED.test(w)), []));
} finally {
  await browser.close();
  site.stop();
}
console.log(failed ? `${failed} wrong.` : 'All is right.');
process.exit(failed ? 1 : 0);
