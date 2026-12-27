import { useEffect, useState, useSyncExternalStore } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { announce, hearChanges } from '../sync';
import type { Captioned, Citation, Figure, Highlight } from '../types';
import { Enlarged } from './Figures';

const known = new Map<string, Promise<Captioned | null>>();
let waiting: { id: string; answer: (c: Captioned | null) => void; fail: (e: unknown) => void }[] = [];

/** All those that a screen asks for at once go in one request. */
async function ask() {
  const all = waiting;
  waiting = [];
  try {
    const found = await api.captioned([...new Set(all.map((w) => w.id))]);
    for (const w of all) w.answer(found[w.id] ?? null);
  } catch (e) {
    for (const w of all) w.fail(e);
  }
}

function captionedBy(id: string, about: string) {
  const key = `${id}|${about}`;
  if (!known.has(key)) {
    if (known.size > 2000) known.clear();
    const answer = new Promise<Captioned | null>((resolve, reject) => {
      if (!waiting.length) setTimeout(ask);
      waiting.push({ id, answer: resolve, fail: reject });
    });
    known.set(key, answer);
    answer.catch(() => known.delete(key));
  }
  return known.get(key)!;
}

let turn = 0;
const showing = new Set<() => void>();
const renew = () => { turn++; known.clear(); for (const show of showing) show(); };
hearChanges((c) => { if (c.what === 'figures') renew(); });
/** The user drew a figure, which is of all that has its caption: they are asked for again, here and in the other windows. */
export const figuresChanged = () => { renew(); announce({ what: 'figures' }); };

/** What is asked: a highlight (`h12`) or a citation (`c345`). `about` is what changes when its passage does, and `on`, whether it is over text. */
export interface About { id: string; about: string; on: boolean }
export const ofMark = (h: Highlight): About => ({ id: `h${h.id}`, about: `${h.sort_index}|${h.text}`, on: h.kind === 'highlight' || h.kind === 'underline' });
export const ofCitation = (c: Citation): About => ({ id: `c${c.id}`, about: `${c.start_page}.${c.start_pos}.${c.end_page}.${c.end_pos}`, on: !!c.start_page });

export function useCaptioned({ id, about, on }: About) {
  const now = useSyncExternalStore((show) => { showing.add(show); return () => { showing.delete(show); }; }, () => turn);
  const [got, setGot] = useState<{ key: string; found: Captioned | null } | null>(null);
  const key = `${id}|${about}`;
  useEffect(() => {
    let mine = true;
    if (on) captionedBy(id, about).then((found) => mine && setGot({ key, found }), () => {});
    return () => { mine = false; };
  }, [key, on, now]);
  return on && got?.key === key ? got.found : null; // while it is asked for again, what there was stays
}

/** The pictures whose caption is in a highlight or in a citation, to show beside its text. A click makes one larger, unless `plain`, inside something that has a click of its own. */
export function CaptionedFigures({ plain, className = 'max-h-60', ...asked }: About & { plain?: boolean; className?: string }) {
  const found = useCaptioned(asked);
  const [open, setOpen] = useState<Figure | null>(null);
  if (!found?.figures.length) return null;
  const image = (f: Figure) => (
    <img src={api.figure(found.document_id, f)} alt={f.alt || tr`Figura`} width={f.width} height={f.height} loading="lazy" decoding="async" draggable={false} className={`block w-auto h-auto max-w-full rounded-sm bg-white ${className}`} />
  );
  return (
    <span className="flex flex-wrap gap-2 my-1.5">
      {found.figures.map((f) => (plain ? <span key={`${f.at}.${f.name}.${f.page}.${f.box}`} className="block max-w-full">{image(f)}</span>
        : <button key={`${f.at}.${f.name}.${f.page}.${f.box}`} type="button" className="block max-w-full !cursor-zoom-in" onClick={() => setOpen(f)} aria-description={tr`Ampliar a figura`}>{image(f)}</button>))}
      {open && <Enlarged doc={found.document_id} figure={open} onClose={() => setOpen(null)} />}
    </span>
  );
}
