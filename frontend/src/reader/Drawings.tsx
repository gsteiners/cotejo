import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { InVault } from '../types';

/**
 * Back from Obsidian, a card just pasted may not be in the file yet: Excalidraw saves every 15 seconds, and not when one leaves its window.
 * So it is asked for at once and some more times, which costs the server little.
 */
const EVERY = 4000, TIMES = 5;

/** A highlight in a file of the vault. The address opens the file there: at the card of a drawing, or at the passage of a note. */
export interface Use { name: string; place: string; url: string; drawing: boolean }

/** Where the highlights of a work are in the user's vault (`services/drawings.py`), by their keys, and which are in a drawing. Null until it is known. */
export function useDrawings(work: number, on: boolean, highlights: number) {
  const [data, setData] = useState<InVault | null>(null);
  const look = useRef(() => {});
  useEffect(() => {
    if (!on) return setData(null);
    let left = 0, timer = 0, busy = false, gone = false;
    const ask = async () => {
      clearTimeout(timer);
      if (busy) return;
      busy = true;
      // What was known stays when it cannot be read; the window of the note says what is wrong with the folder.
      const now = await api.drawings(work).catch(() => null);
      busy = false;
      if (gone) return;
      if (now) setData((before) => (JSON.stringify(before) === JSON.stringify(now) ? before : now));
      if (left-- > 0 && !document.hidden) timer = window.setTimeout(ask, EVERY);
    };
    look.current = () => { left = TIMES; ask(); };
    const back = () => look.current();
    ask();
    addEventListener('focus', back);
    return () => { gone = true; clearTimeout(timer); removeEventListener('focus', back); look.current = () => {}; };
  }, [work, on, highlights]);
  const drawn = useMemo(() => new Set(data ? Object.keys(data.marks).filter((key) => data.marks[key].some(([n]) => data.files[n].drawing)) : []), [data]);
  const usesOf = (key: string): Use[] => (data?.marks[key] ?? []).map(([n, at]) => ({ ...data!.files[n], url: `${data!.files[n].url}${at && `%23%5E${encodeURIComponent(at)}`}` }));
  return { drawn, usesOf, lookAgain: () => look.current() };
}

/** The drawings and notes where a highlight is. Nothing when it is in none. */
export function UsedIn({ uses }: { uses: Use[] }) {
  if (!uses.length) return null;
  const drawings = uses.filter((u) => u.drawing).length, notes = uses.length - drawings;
  const said = [drawings > 0 && (drawings === 1 ? tr`1 esquema` : tr`${drawings} esquemas`), notes > 0 && (notes === 1 ? tr`1 nota` : tr`${notes} notas`)].filter(Boolean) as string[];
  return (
    <section>
      <h3 className="label">{said.length > 1 ? tr`Em ${said[0]} e ${said[1]}` : tr`Em ${said[0]}`}</h3>
      <ul className="text-xs space-y-1">
        {uses.map((u) => (
          <li key={u.url} className="break-words">
            <a className="link" href={u.url} title={tr`Abrir no Obsidian`}>{u.name}</a>
            <span className="text-muted"> · {u.drawing ? tr`esquema` : tr`nota`}{u.place !== '.' && ` · ${u.place}`}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
