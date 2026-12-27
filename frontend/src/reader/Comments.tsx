import { RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { tr } from '../lang';
import type { Highlight } from '../types';
import type { Range } from './text';

/** What is being commented: a highlight or, with no `id`, a passage that becomes one when its comment is finished. */
export interface Writing {
  id: number | null;
  range: Range | null;
  /** What had been written when it could not be saved; each try is another `turn`. */
  draft?: string;
  turn: number;
}

/** The comments of the first view. The second one has none. */
export interface CommentsShown {
  /** All the highlights of the work, as the list has them. */
  marks: Map<number, Highlight>;
  /** The text goes beside the page where there is room for it. */
  show: 'text' | 'marks' | 'none';
  writing: Writing | null;
  onOpen: (h: Highlight) => void;
  /** `away` when the user went on to something else, and not when they said it was finished. */
  onDone: (text: string, away: boolean) => void;
}

/** Where a highlight, or the passage being commented, is on its page: its first line, and the end of the last. `mark` is null for a passage. */
export interface Spot { mark: Highlight | null; x: number; y: number; bottom: number }

const GAP = 6;
const LINE = 16;
const FRAME = 14; // the padding and the border of a card
const LEAST = FRAME + LINE;
const MOST = FRAME + 10 * LINE; // a longer comment is cut, and opens whole
const LEAD = 14; // from the page to the cards
const NARROW = 130;
const WIDE = 280;
const MARK = 18;
const PEN = 340;

const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(high, v));

/**
 * Puts each thing beside its place, between two heights, without one covering another. Those that together do not fit are cut, the tallest
 * first. Null when they would not fit even with `least` each. They must come in the order of the page.
 */
export function arrange(items: { y: number; tall: number }[], from: number, to: number, least: number, gap = GAP) {
  if (!items.length) return [];
  let left = to - from - gap * (items.length - 1);
  if (least * items.length > left) return null;
  let cap = Infinity;
  [...items].sort((a, b) => a.tall - b.tall).some(({ tall }, i) => {
    const share = left / (items.length - i);
    if (tall > share) cap = share;
    left -= tall;
    return tall > share;
  });
  let free = from;
  const placed = items.map(({ y, tall }) => {
    const height = Math.min(tall, cap);
    const top = Math.max(y, free);
    free = top + height + gap;
    return { top, height };
  });
  let end = to;
  for (const p of placed.reverse()) {
    p.top = Math.min(p.top, end - p.height);
    end = p.top - gap;
  }
  return placed.reverse();
}

const whole = (lines: number) => FRAME + Math.max(1, Math.floor(lines)) * LINE;

/**
 * The comments of a page of a PDF, or of a chapter of an EPUB, laid over it: the text beside the page or, without room, only a mark at its
 * edge. Nothing here takes space, so the page never moves. Each page arranges its own, and scrolling does not change where they are.
 */
export function Comments({ spots, width, height, room, scroller, on, marked }: {
  spots: Spot[]; width: number; height: number; /** What is free to the right of the page. */ room: number; scroller: RefObject<HTMLElement | null>; on: CommentsShown; marked: number | null;
}) {
  const root = useRef<HTMLDivElement>(null);
  const pen = on.writing && spots.find((s) => (on.writing!.id ? s.mark?.id === on.writing!.id : !s.mark));
  const listed = on.show === 'none' ? [] : spots.filter((s) => s !== pen && s.mark?.comment.trim()).sort((a, b) => a.y - b.y || a.x - b.x);
  const beside = room >= LEAD + NARROW + 8;
  const wide = Math.min(WIDE, room - LEAD - 8);

  /** What is on the screen, measured from the corner of the page. */
  const [seen, setSeen] = useState({ top: 0, bottom: 0, left: 0, right: 0 });
  const look = () => {
    if (!scroller.current) return; // the text may come before the column, and it is measured again right after
    const [box, page] = [scroller.current!, root.current!].map((el) => el.getBoundingClientRect());
    const top = box.top - page.top;
    const left = box.left - page.left;
    const now = { top, bottom: top + scroller.current!.clientHeight, left, right: left + scroller.current!.clientWidth };
    setSeen((was) => ((pen ? was.top === now.top && was.bottom === now.bottom && was.left === now.left : true) && was.right === now.right ? was : now));
  };
  useLayoutEffect(look);
  useEffect(() => {
    if (!pen) return;
    const el = scroller.current!;
    el.addEventListener('scroll', look, { passive: true });
    return () => el.removeEventListener('scroll', look);
  }, [!!pen]);

  // How tall each comment is depends on where its lines break, so they are drawn, measured and only then put in place.
  const [tall, setTall] = useState<Record<string, number>>({});
  useLayoutEffect(() => {
    const now: Record<string, number> = {};
    for (const p of root.current!.querySelectorAll<HTMLElement>('[data-comment]')) now[p.dataset.comment!] = p.scrollHeight;
    const box = root.current!.querySelector<HTMLElement>('[data-pen]');
    if (box) now.pen = box.offsetHeight;
    if (Object.entries(now).some(([k, v]) => tall[k] !== v)) setTall({ ...tall, ...now });
  });

  const penTall = tall.pen ?? 0;
  const penWide = beside ? wide : Math.min(PEN, seen.right - seen.left - 16);
  /** Always on the screen: a field that is not would make the browser scroll the page at the first letter. */
  const onScreen = (top: number) => clamp(top, seen.top + 8, Math.max(seen.top + 8, seen.bottom - penTall - 8));
  const penTop = !pen ? 0 : beside ? onScreen(pen.y)
    : onScreen(pen.bottom + 8 + Math.max(penTall, 180) <= seen.bottom || pen.y - penTall - 8 < seen.top ? pen.bottom + 8 : pen.y - penTall - 8);

  const cards = (() => {
    if (on.show !== 'text' || !beside) return null;
    const put = (some: Spot[], from: number, to: number) => arrange(some.map((s) => ({ y: s.y, tall: Math.min(MOST, whole((tall[s.mark!.id] ?? LINE) / LINE + 0.5)) })), from, to, LEAST)
      ?.map((p, i) => ({ ...p, height: whole((p.height - FRAME) / LINE), spot: some[i] })) ?? null;
    if (!pen) return put(listed, 0, height);
    // Those beside the comment being written make way for it.
    const above = listed.filter((s) => s.y <= pen.y);
    return [...(put(above, 0, penTop - GAP) ?? []), ...(put(listed.slice(above.length), penTop + penTall + GAP, Math.max(height, penTop + penTall)) ?? [])];
  })();
  const marks = cards ? null : arrange(listed.map((s) => ({ y: s.y, tall: MARK })), 0, height, MARK, 2) ?? listed.map((s) => ({ top: s.y, height: MARK }));
  const said = (h: Highlight) => ({ 'aria-label': tr`Comentário: ${h.comment}`, title: h.embedded ? h.comment : tr`${h.comment}\n\nClique para mudar.`, onClick: () => on.onOpen(h) });

  return (
    <div ref={root} className="absolute inset-0 pointer-events-none select-none" onPointerDown={(e) => e.stopPropagation()}>
      {cards && (
        <svg className="absolute top-0 overflow-visible" style={{ left: width }} width={LEAD} height={1} aria-hidden>
          {cards.map(({ top, spot }) => <path key={spot.mark!.id} d={`M0 ${spot.y + 8}L${LEAD} ${top + 12}`} stroke={spot.mark!.color || 'var(--color-line)'} strokeWidth="1.5" strokeOpacity="0.6" />)}
        </svg>
      )}
      {cards?.map(({ top, height: high, spot: { mark: h } }) => (
        <button key={h!.id} {...said(h!)} className={`absolute block text-left text-xs leading-4 px-2 py-1.5 bg-raised border border-line border-l-4 rounded pointer-events-auto hover:border-muted ${h!.id === marked ? 'outline-2 outline-[#e76624]' : ''}`}
          style={{ left: width + LEAD, top, width: wide, height: high, borderLeftColor: h!.color || undefined }}>
          <span data-comment={h!.id} className="[display:-webkit-box] [-webkit-box-orient:vertical] overflow-hidden whitespace-pre-wrap wrap-anywhere" style={{ WebkitLineClamp: (high - FRAME) / LINE }}>{h!.comment}</span>
        </button>
      ))}
      {marks?.map(({ top }, i) => {
        const h = listed[i].mark!;
        return (
          <button key={h.id} {...said(h)} className={`absolute grid place-items-center rounded-sm shadow pointer-events-auto border border-black/40 ${h.id === marked ? 'outline-2 outline-[#e76624]' : 'hover:outline-2 hover:outline-accent'}`}
            style={{ left: Math.min(width - MARK / 2, seen.right - MARK - 2), top, width: MARK, height: MARK, background: h.color || '#aaa' }}>
            <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="#111" strokeWidth="1.3" strokeLinejoin="round" aria-hidden><path d="M1.5 2h9v6h-5L3 10.5V8H1.5z" /></svg>
          </button>
        );
      })}
      {pen && <Pen key={`${on.writing!.id}|${on.writing!.range}|${on.writing!.turn}`} mark={pen.mark} draft={on.writing!.draft} onDone={on.onDone}
        style={{ top: penTop, width: penWide, left: beside ? width + LEAD : clamp(pen.x, seen.left + 8, Math.max(seen.left + 8, seen.right - penWide - 8)) }} />}
    </div>
  );
}

/** Where a comment is written. Leaving it saves, as in the panel. */
function Pen({ mark, draft, style, onDone }: { mark: Highlight | null; draft?: string; style: React.CSSProperties; onDone: CommentsShown['onDone'] }) {
  const was = mark?.comment ?? '';
  const [text, setText] = useState(draft ?? was);
  const [leaving, setLeaving] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const told = useRef(false);
  const locked = !!mark?.embedded;
  const changed = !locked && text !== was;
  const finish = useRef((_away: boolean) => {});
  finish.current = (away) => {
    if (told.current) return;
    told.current = true;
    setLeaving(true);
    onDone(text, away);
  };
  const unsaved = useRef(false);
  unsaved.current = changed;
  useLayoutEffect(() => {
    field.current!.focus({ preventScroll: true });
    field.current!.setSelectionRange(text.length, text.length);
    return () => { if (unsaved.current) finish.current(true); }; // its page may go away while it is being written
  }, []);
  useEffect(() => {
    if (!changed) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener('beforeunload', warn);
    return () => removeEventListener('beforeunload', warn);
  }, [changed]);
  return (
    <div data-pen className="absolute z-20 bg-raised border border-line rounded-lg shadow-lg p-2 pointer-events-auto" style={style} onMouseDown={(e) => { if (e.target !== field.current) e.preventDefault(); }}>
      <textarea ref={field} className="field field-sizing-content block min-h-20 max-h-56 resize-none select-text" aria-label={tr`Comentário`} placeholder={tr`Comentário`} value={text} readOnly={locked || leaving} onChange={(e) => setText(e.target.value)}
        onBlur={() => { if (document.activeElement !== field.current) finish.current(true); /* or it is the window that lost the focus */ }}
        onKeyDown={(e) => { if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); e.stopPropagation(); finish.current(false); } }} />
      <p className="text-[11px] text-muted mt-1">{locked ? tr`Está dentro do arquivo PDF, e só pode ser visto.` : mark ? tr`Esc ou Ctrl+Enter termina.` : tr`O trecho é destacado quando você termina (Esc ou Ctrl+Enter).`}</p>
    </div>
  );
}
