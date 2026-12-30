import type { api as Real } from '../api';
import { fold } from '../codes/shared';
import { tr } from '../lang';
import type { CodedPassages, CrossReadings, Figure, MapPassage } from '../types';
import { cropName, figureName, Kept, KeptFocus, nameOf } from './kept';

/** What answers in the place of the program, in a map taken away as a page. */
let kept: Kept;
let passages = new Map<number, MapPassage>();
export function answerFrom(given: Kept) {
  kept = given;
  passages = new Map(given.passages.map((p) => [p.id, p]));
}

/** As many as `MOST`, in `services/maps.py`. */
const MOST = 200;

async function answer<T>(method: string, args: unknown[]): Promise<T> {
  const found = kept.answers[nameOf(method, args)];
  if (found === undefined) throw new Error(tr`Isto não veio neste arquivo. Para ver, abra o mapa no Cotejo.`);
  return found as T;
}
const some = (ids: number[]) => ids.flatMap((id) => passages.get(id) ?? []);

const own: Partial<typeof Real> = {
  async mapPassages(ids) {
    const asked = new Set(ids);
    const found = kept.passages.filter((p) => asked.has(p.id));
    const works = new Set(found.map((p) => p.work_id));
    return { works: kept.works.filter((w) => works.has(w.id)), passages: found };
  },
  async marks(ids) {
    const asked = new Set(ids);
    const items = kept.marks.filter((i) => asked.has(Number(i.id.slice(1))));
    const groups: CodedPassages['groups'] = kept.works.flatMap((work) => { const its = items.filter((i) => i.work_id === work.id); return its.length ? [{ work, total: its.length, items: its }] : []; });
    return { total: items.length, groups };
  },
  async captioned(ids) {
    return Object.fromEntries(ids.flatMap((id) => (kept.figures[id] ? [[id, kept.figures[id]]] : [])));
  },
  figure: (doc: number, f: Figure) => kept.pictures[figureName(doc, f)] ?? '',
  cropImage: (id) => kept.pictures[cropName(id)] ?? '',
  /** All of them came, and the search is made here. */
  async crossReadings(scope, kind, q) {
    const all = await answer<CrossReadings>('crossReadings', [scope, kind]);
    const words = fold(q).split(/\s+/).filter(Boolean);
    const found = all.sources.filter((s) => { const text = fold(`${s.author} ${s.title} ${s.year || ''}`); return words.every((w) => text.includes(w)); });
    return { ...all, total: found.length, sources: found.slice(0, MOST) };
  },
  async focus(event) {
    const found = await answer<KeptFocus>('focus', [event]);
    return { ...found, note: some(found.note), paragraph: some(found.paragraph), same: some(found.same) };
  },
  ledger: (source, { thinker_id, name }, limit) => answer('ledger', [source, { thinker_id, name }, limit]),
};
export const api = new Proxy(own, { get: (its, method: string) => its[method as keyof typeof own] ?? ((...args: unknown[]) => answer(method, args)) }) as typeof Real;
