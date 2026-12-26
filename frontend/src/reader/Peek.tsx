import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { tr } from '../lang';
import type { Citation, Note } from '../types';

/** The number of a note under the mouse, and where it is on the screen. */
export interface Called { note: Note; box: { left: number; top: number; bottom: number } }

const WIDTH = 380;
const GAP = 6;
const OPENS = 350;
const CLOSES = 250; // the time to go from the number to the box

/** The note whose number the mouse rests on. `over` may be called at every move of the mouse. */
export function usePeek() {
  const [peek, setPeek] = useState<Called | null>(null);
  const timer = useRef(0);
  const under = useRef<number | null>(null);
  const over = useCallback((called: Called | null) => {
    const id = called?.note.id ?? null;
    if (id === under.current) return;
    under.current = id;
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setPeek(called), called ? OPENS : CLOSES);
  }, []);
  /** The mouse went into the box. */
  const hold = useCallback((id: number) => { clearTimeout(timer.current); under.current = id; }, []);
  const close = useCallback(() => { clearTimeout(timer.current); under.current = null; setPeek(null); }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  return { peek, over, hold, close };
}

/** The text of a note and what it cites, beside its number. It does not take the focus, and goes away when the page moves. */
export function Peek({ called: { note, box: at }, citations, onCitation, onHold, onLeave, onClose }: {
  called: Called; /** Null in a work whose citations were not read. */ citations: Citation[] | null; onCitation: (c: Citation) => void; onHold: () => void; onLeave: () => void; onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = box.current!;
    const under = at.bottom + GAP;
    el.style.top = `${under + el.offsetHeight + GAP <= innerHeight ? under : Math.max(GAP, at.top - GAP - el.offsetHeight)}px`;
    el.style.left = `${Math.max(GAP, Math.min(at.left - 24, innerWidth - el.offsetWidth - GAP))}px`;
  });
  useEffect(() => {
    const moved = (e: Event) => { if (!box.current!.contains(e.target as Node)) onClose(); };
    // Before the shortcuts of the Reader, where Esc lets go of what is selected.
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape' && !(e.target as HTMLElement).closest('dialog')) { e.stopImmediatePropagation(); onClose(); } };
    addEventListener('scroll', moved, true);
    addEventListener('resize', onClose);
    addEventListener('keydown', escape, true);
    return () => { removeEventListener('scroll', moved, true); removeEventListener('resize', onClose); removeEventListener('keydown', escape, true); };
  }, [onClose]);
  return (
    <div ref={box} role="group" aria-label={tr`Texto da nota`} className="card fixed z-30 shadow-lg p-3 max-w-[calc(100vw-12px)]" style={{ width: WIDTH }} onPointerEnter={onHold} onPointerLeave={onLeave}>
      <p className="text-xs text-muted mb-1">{note.number === '?' ? tr`Nota sem número legível` : tr`Nota ${note.number}`}</p>
      <p className="quote overflow-y-auto max-h-[35vh] whitespace-pre-line wrap-anywhere">{note.text}</p>
      {citations && (
        <div className="mt-2 pt-2 border-t border-line text-xs">
          {!citations.length && <p className="text-muted">{tr`Nenhuma citação foi lida nesta nota.`}</p>}
          <ul className="overflow-y-auto max-h-[20vh]">
            {citations.map((c) => (
              <li key={c.id}>
                <button className="row block w-full text-left px-1 py-0.5" onClick={() => onCitation(c)} title={tr`Abrir esta citação no painel`}>
                  <span className="font-medium">{c.cited_author_name || tr`Autor não identificado`}</span>
                  <span className="text-muted">{c.cited_title && `, ${c.cited_title}`}{c.cited_year ? `, ${c.cited_year}` : ''}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
