import { useEffect, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import type { Captioned, Figure } from '../types';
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

/**
 * The pictures whose caption is in a highlight (`h12`) or in a citation (`c345`), to show beside its text. `about` is what changes when its
 * passage does, and `on`, whether it is over text. A click makes one larger, unless `plain`, inside something that has a click of its own.
 */
export function CaptionedFigures({ id, about, on, plain, className = 'max-h-60' }: { id: string; about: string; on: boolean; plain?: boolean; className?: string }) {
  const [found, setFound] = useState<Captioned | null>(null);
  const [open, setOpen] = useState<Figure | null>(null);
  useEffect(() => {
    let mine = true;
    setFound(null);
    if (on) captionedBy(id, about).then((c) => mine && setFound(c), () => {});
    return () => { mine = false; };
  }, [id, about, on]);
  if (!found) return null;
  const image = (f: Figure) => (
    <img src={api.figure(found.document_id, f)} alt={f.alt || tr`Figura`} width={f.width} height={f.height} loading="lazy" decoding="async" draggable={false} className={`block w-auto h-auto max-w-full rounded-sm bg-white ${className}`} />
  );
  return (
    <span className="flex flex-wrap gap-2 my-1.5">
      {found.figures.map((f) => (plain ? <span key={`${f.page}.${f.at}.${f.name}`} className="block max-w-full">{image(f)}</span>
        : <button key={`${f.page}.${f.at}.${f.name}`} type="button" className="block max-w-full !cursor-zoom-in" onClick={() => setOpen(f)} aria-description={tr`Ampliar a figura`}>{image(f)}</button>))}
      {open && <Enlarged doc={found.document_id} figure={open} onClose={() => setOpen(null)} />}
    </span>
  );
}
