import { api } from '../api';
import { urlOf } from '../cards/gather';
import { above, find } from '../codes/shared';
import { LEAST } from '../maps/Network';
import { twoOf } from '../maps/CurrentsCrossed';
import { loadPassages } from '../maps/shared';
import { WHOLE } from '../focus';
import { LOCALE, tr } from '../lang';
import { CodeTree, Collection, CurrentNode, Ledger, MapPassage, MapWork, Memo, Scope, SharedUniverse, STANCES, Universe, UniverseNode } from '../types';
import { authorsOf } from '../views/Maps';
import { cropName, figureName, Item, Kept, KeptFocus, nameOf } from './kept';

type Api = typeof api;
type Answer<K extends keyof Api> = Api[K] extends (...args: never[]) => Promise<infer T> ? T : never;
export interface Progress { done: number; all: number }
interface With { /** The passages and the comments, and not only what is counted. */ texts: boolean; codes: CodeTree | null; collections: Collection[] }

/** How many requests go together. */
const TOGETHER = 6;
/** Of the citations that can be put in the middle one after the other: a book may have thousands. */
const CENTRES = 400;
/** What the screen shows of a passage, at most (`PassageCard`). */
const LONGEST = 900;

const flat = (nodes: CurrentNode[]): CurrentNode[] => nodes.flatMap((n) => [n, ...flat(n.children)]);
const short = (text: string, most: number) => text.slice(0, most + 1); // one more, so that the screen says that it was cut
/** All the numbers in the lists with this name, at any depth. */
function numbers(name: 'ids' | 'marks', part: unknown, found = new Set<number>()): Set<number> {
  if (Array.isArray(part)) for (const p of part) numbers(name, p, found);
  else if (part && typeof part === 'object') for (const [k, v] of Object.entries(part)) if (k === name) for (const n of v as number[]) found.add(n); else numbers(name, v, found);
  return found;
}
/** Only what `UniverseNode` says: the server sends more. */
const person = ({ key, thinker_id, name, events, texts_count, works_cited, first_year, deepest_engagement, stances, dominant_stance, top_work_title, also, back }: UniverseNode): UniverseNode =>
  ({ key, thinker_id, name, events, texts_count, works_cited, first_year, deepest_engagement, stances, dominant_stance, top_work_title, also, back });

/** Asks for all that the map that is open may ask for, whatever is clicked in it. */
export async function gather(map: string, title: string, params: URLSearchParams, scope: Scope, { texts, codes, collections }: With, say: (p: Progress) => void): Promise<Kept> {
  const answers: Kept['answers'] = {};
  const about: string[] = [];
  const focused: MapPassage[] = [];
  const focusedWorks: MapWork[] = [];
  let [done, all] = [0, 0];
  const absent = tr`(trecho não incluído neste arquivo)`;

  /** Does something with each, some at once. */
  async function each<T>(list: T[], work: (one: T) => Promise<unknown>) {
    all += list.length;
    say({ done, all });
    const left = list.values();
    await Promise.all(Array.from({ length: TOGETHER }, async () => { for (const one of left) { await work(one); say({ done: ++done, all }); } }));
  }
  async function keep<K extends keyof Api>(method: K, ...args: Parameters<Api[K]>): Promise<Answer<K>> {
    const name = nameOf(method, args);
    return (answers[name] ??= await (api[method] as (...a: unknown[]) => Promise<unknown>)(...args)) as Answer<K>;
  }

  const { collection, current, year_from, year_to, code, match, reviewed, stance } = scope;
  /** The codes the rows of a table may come to be: those chosen, all of them, and each that has others inside. */
  const inside = [...new Set((codes?.codes ?? []).flatMap((c) => above(c.key)))];
  const opened: Scope[] = [scope, { ...scope, code: undefined, match: undefined }, ...inside.map((key) => ({ ...scope, code: [key], match: undefined }))];
  const crossed = <A, B>(a: A[], b: readonly B[]) => a.flatMap((x) => b.map((y) => [x, y] as const));

  /** What the AI wrote may quote the passages. */
  const written = (memo: Memo | null) => (texts ? memo : null);
  // The three answers about authors come with passages that no screen shows: of them, only what the types say is kept.
  const ledger = (l: Ledger): Ledger => ({
    source: { id: l.source.id, name: l.source.name }, target_name: l.target_name, total_events: l.total_events, listed: l.listed, cited_back: l.cited_back, answer: l.answer, read: l.read, memo: written(l.memo),
    texts: l.texts.map((t) => ({
      work_id: t.work_id, title: t.title, year: t.year,
      events: t.events.map(({ id, cited_title, cited_year, stance, page_num, printed_page, quote_passage, explanation }) =>
        ({ id, cited_title, cited_year, stance, page_num, printed_page, quote_passage: texts ? quote_passage : absent, explanation: texts ? explanation : '' })),
    })),
  });
  const ledgers = async (source: number, people: { thinker_id: number | null; name: string }[], limit: Scope) => {
    const back = new Set<number>();
    await each(people, async ({ thinker_id, name }) => {
      const l = await api.ledger(source, { thinker_id, name }, limit);
      answers[nameOf('ledger', [source, { thinker_id, name }, limit])] = ledger(l);
      if (l.cited_back) back.add(l.cited_back.thinker_id);
    });
    // The panel turns to the other way, and the list may say of somebody what the panel of another spelling does not.
    for (const p of people as UniverseNode[]) if (p.back) back.add(p.back.thinker_id);
    await each([...back], async (id) => { answers[nameOf('ledgerBack', [id, source, limit])] = ledger(await api.ledgerBack(id, source, limit)); });
  };
  const citation: Scope = { code, match, reviewed, stance };

  if (map === 'rede') {
    await keep('network', scope);
    const { most } = await keep('coupling', scope, Number(params.get('minimo')) || LEAST[0]);
    await each(LEAST.filter((n) => n <= most || n === LEAST[0]), (n) => keep('coupling', scope, n));
    await each(['collection', 'current'] as const, (by) => keep('groups', { collection, current }, by));
  } else if (map === 'tempo') await keep('ages', scope);
  else if (map === 'fontes') {
    await keep('sources', scope);
    await each(crossed(['work', 'collection', 'current'] as const, [false, true]), ([by, single]) => keep('sourceMatrix', scope, by, single));
  }
  else if (map === 'cocitados') await each(['author', 'work'] as const, (by) => keep('citedTogether', scope, by));
  else if (map === 'apud') await keep('apud', scope);
  else if (map === 'leituras') {
    // The search asks the server; there it is made over all of them.
    await each(['work', 'primary'] as const, async (kind) => { answers[nameOf('crossReadings', [scope, kind])] = await api.crossReadings(scope, kind, '', true); });
  } else if (map === 'temas') await each(crossed(opened, ['author', 'work', 'primary'] as const), ([s, by]) => keep('themes', s, by));
  else if (map === 'matriz') await each(crossed(crossed(opened, ['work', 'collection', 'current'] as const), [false, true]), ([[s, by], one]) => keep('codeMatrix', s, by, one));
  else if (map === 'juntos') await each(crossed(crossed(opened, ['highlight', 'page'] as const), [false, true]), ([[s, near], one]) => keep('codesTogether', s, near, one));
  else if (map === 'vocabulario') {
    const notes = !!params.get('notas');
    const words = { collection, current, year_from, year_to };
    await each(crossed(['term', 'place'] as ('term' | 'place')[], ['work', 'collection', 'current'] as const), ([kind, by]) => keep('vocabulary', words, kind, by, notes));
    const found = await Promise.all((['term', 'place'] as const).map((kind) => keep('vocabulary', words, kind, 'work', notes)));
    // One work after the other, as the program keeps the text of the last ones it read.
    const places = found.flatMap(({ rows, works }) => rows.flatMap((r) => works.filter((w) => r.counts[w.id]).map((w) => [r.id, w.id] as const))).sort((a, b) => a[1] - b[1]);
    await each(places, async ([id, work]) => {
      const p = await keep('vocabularyPassages', id, work, notes);
      if (!texts) answers[nameOf('vocabularyPassages', [id, work, notes])] = { ...p, hits: p.hits.map((h) => ({ ...h, before: '', after: '' })) };
    });
  } else if (map === 'livro') {
    const work = Number(params.get('obra'));
    if (!work) throw new Error(tr`Escolha uma obra antes de exportar.`);
    const first = await keep('bookMap', work, 'author', '', citation);
    about.push(`${first.work.author}, ${first.work.title}`);
    await each(crossed(['author', 'work', 'primary'] as ('author' | 'work' | 'primary')[], ['', ...first.splits.map(String), params.get('linhas') ?? '']), ([by, split]) => keep('bookMap', work, by, split, citation));
  } else if (map === 'foco') {
    const centre = Number(params.get('c'));
    if (!centre) throw new Error(tr`Escolha uma obra ou uma citação antes de exportar.`);
    // From one to those around it, the nearest first.
    const asked = new Set([centre]);
    for (let next = [centre]; next.length;) {
      const now = next;
      next = [];
      await each(now, async (id) => {
        const f = await api.focus(id);
        const ids = [f.note, f.paragraph, f.same].map((list) => list.map((p) => p.id));
        answers[nameOf('focus', [id])] = {
          work: f.work, note: ids[0], paragraph: ids[1], same: ids[2], elsewhere: f.elsewhere,
          centre: texts ? f.centre : { ...f.centre, quote_passage: absent, note_text: '', context_before: '', context_after: '' },
        } satisfies KeptFocus;
        focused.push(...f.note, ...f.paragraph, ...f.same);
        focusedWorks.push(f.work);
        for (const near of ids.flat()) if (!asked.has(near) && asked.size < CENTRES) { asked.add(near); next.push(near); }
      });
    }
    const { work } = answers[nameOf('focus', [centre])] as KeptFocus;
    about.push(`${work.author}, ${work.title}`);
  } else if (map === 'cruzar') {
    const currents = await keep('currents');
    if (flat(currents).filter((n) => n.authors).length < 2) throw new Error(tr`Não há duas correntes para cruzar.`);
    const [a, b] = twoOf(currents, params);
    about.push([a, b].map((id) => flat(currents).find((n) => n.id === id)!.name).join(tr` e `));
    await keep('crossCurrents', a, b, scope);
  } else {
    const limit = { ...citation, collection };
    const [a, b] = authorsOf(await keep('citingAuthors', { collection }), params);
    if (!a) throw new Error(tr`Nenhum autor com citações`);
    if (map === 'comparar') {
      if (!b) throw new Error(tr`É preciso um segundo autor`);
      const s = await keep('shared', a, b, limit);
      answers[nameOf('shared', [a, b, limit])] = {
        thinker_a: s.thinker_a, thinker_b: s.thinker_b, summary_a: s.summary_a, summary_b: s.summary_b, cross_citations: s.cross_citations, jaccard: s.jaccard, same_works: s.same_works,
        only_a: s.only_a.map(person), only_b: s.only_b.map(person), essay: written(s.essay),
        shared_persons: s.shared_persons.map(({ key, thinker_id, name, a_events, a_depth, b_events, b_depth, min_events, log_ratio }) => ({ key, thinker_id, name, a_events, a_depth, b_events, b_depth, min_events, log_ratio })),
      } satisfies SharedUniverse;
      // Clicking on one that both cite opens the side that does it most.
      await ledgers(a, [...s.only_a, ...s.shared_persons.filter((p) => p.a_events >= p.b_events)], limit);
      await ledgers(b, [...s.only_b, ...s.shared_persons.filter((p) => p.a_events < p.b_events)], limit);
    } else {
      const u = await keep('universe', a, limit);
      answers[nameOf('universe', [a, limit])] = { thinker: u.thinker, summary: u.summary, nodes: u.nodes.map(person), essay: written(u.essay) } satisfies Universe;
      await ledgers(a, u.nodes, limit);
    }
  }

  // What is behind the points.
  const [passages, works] = [new Map<number, MapPassage>(), new Map<number, MapWork>()];
  /** The note is only shown without a passage, and what comes before and after, only of the one in the middle (`focus`). */
  const slim = (p: MapPassage): MapPassage => (texts
    ? { ...p, quote_passage: short(p.quote_passage, LONGEST), note_text: p.quote_passage ? '' : short(p.note_text, LONGEST), context_before: '', context_after: '' }
    : { ...p, quote_passage: absent, note_text: '', context_before: '', context_after: '' });
  const ids = [...numbers('ids', answers)];
  await each(Array.from({ length: Math.ceil(ids.length / 500) }, (_, i) => ids.slice(i * 500, (i + 1) * 500)), async (some) => {
    const found = await loadPassages(some);
    for (const w of found.works) works.set(w.id, w);
    for (const p of found.passages) passages.set(p.id, slim(p));
  });
  for (const w of focusedWorks) works.set(w.id, w);
  for (const p of focused) if (!passages.has(p.id)) passages.set(p.id, slim(p));

  const marked = [...numbers('marks', answers)];
  const marks: Item[] = [];
  await each(Array.from({ length: Math.ceil(marked.length / 500) }, (_, i) => marked.slice(i * 500, (i + 1) * 500)), async (some) => {
    for (const g of (await api.marks(some)).groups) {
      works.set(g.work.id, g.work);
      marks.push(...g.items.map((i) => (texts ? i : { ...i, text: absent, comment: '', area: null })));
    }
  });
  const byYear = [...works.values()].sort((a, b) => a.year - b.year || a.id - b.id);
  // In a book, those of a page came already in their order, and sorting does not change it.
  const inOrder = new Map(byYear.map((w, i) => [w.id, i]));
  const ordered = <T extends { work_id: number; page_num: number }>(list: T[]) => list.sort((a, b) => inOrder.get(a.work_id)! - inOrder.get(b.work_id)! || a.page_num - b.page_num);

  // The figures whose captions are in them, and the crops.
  const [figures, pictures]: [Kept['figures'], Kept['pictures']] = [{}, {}];
  if (texts) {
    const picture = async (name: string, address: string) => {
      const answer = await fetch(address);
      if (answer.ok) pictures[name] = await urlOf(await answer.blob()); // one whose file is not there says so on the screen
    };
    const asked = [...[...passages.values()].filter((p) => p.quote_passage).map((p) => `c${p.id}`), ...Object.values(answers).flatMap((a) => (a as Partial<KeptFocus>).centre?.id ?? []).map((id) => `c${id}`), ...marks.filter((i) => !i.area).map((i) => i.id)];
    await each(Array.from({ length: Math.ceil(asked.length / 3000) }, (_, i) => asked.slice(i * 3000, (i + 1) * 3000)), async (some) => { Object.assign(figures, await api.captioned(some)); });
    const drawn = new Map(Object.values(figures).flatMap((c) => c.figures.map((f) => [figureName(c.document_id, f), api.figure(c.document_id, f)] as const)));
    await each([...drawn], ([name, address]) => picture(name, address));
    await each(marks.filter((i) => i.area), (i) => { const id = Number(i.id.slice(1)); return picture(cropName(id), api.cropImage(id, i.area!, 840)); });
  }

  // There are no filters there, so it is said what they were. A map that takes none of these has nothing to say.
  if (collection && map !== 'livro' && map !== 'foco') about.push(tr`coleção ${collections.find((c) => c.key === collection)?.name ?? collection}`);
  const overMany = !['livro', 'foco', 'citados', 'comparar'].includes(map);
  if (overMany && current) about.push(tr`corrente ${flat((await api.mapFilters()).currents).find((n) => n.id === current)?.name ?? current}`);
  if (overMany && (year_from || year_to)) about.push(year_from && year_to ? tr`obras de ${year_from} a ${year_to}` : year_from ? tr`obras a partir de ${year_from}` : tr`obras até ${year_to}`);
  if (map !== 'foco' && map !== 'vocabulario') {
    const named = (code ?? []).map((key) => find(codes, key)?.path ?? key).join(match ? tr` e ` : tr` ou `);
    if (named) about.push(code!.length > 1 ? tr`códigos ${named}` : tr`código ${named}`);
    if (map !== 'matriz' && map !== 'juntos') {
      if (reviewed) about.push(tr`só citações conferidas`);
      if (stance) about.push(tr`atitude: ${STANCES[stance].label}`);
    }
  }
  if (!texts) about.push(tr`sem os trechos`);
  // Who was marked for a current is of the user, and there nobody can be marked.
  const { marcados, ...shown } = Object.fromEntries(params);

  return {
    map, title, about, answers, figures, pictures, works: byYear, passages: ordered([...passages.values()]), marks: ordered(marks),
    params: new URLSearchParams({ ...shown, colecao: collection || WHOLE }).toString(),
    at: new Date().toLocaleDateString(LOCALE),
    // The notes on the codes are of the user, and no map shows them but in passing.
    codes: codes && { codes: codes.codes.map((c) => ({ ...c, memo: '' })), pinned: [], recent: [], undoable: null, synced: true, key: '' },
  };
}
