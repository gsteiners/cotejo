import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useCodeDrop } from '../codes/drop';
import { tr } from '../lang';
import { isLight, useTheme } from '../theme';
import type { Box, Citation, DocumentInfo, Figure, Note, PageContent, PageInfo, TextFix } from '../types';
import { Loading } from '../ui';
import { FONTS, LEADINGS, Look, THEMES, WIDTHS } from './Appearance';
import { Comments, CommentsShown, Spot } from './Comments';
import { Enlarged, FigureBox } from './Figures';
import { PdfPages, Target, edgeTitle } from './PdfPages';
import type { Called } from './Peek';
import { COLOURS, Point, Range, before, calledAt, highlightToCode, leaveAt, markerOf, notePieces, onPage, passageOf, piecesOf, usePage, useTwice, wordIn } from './text';
import { useWheelZoom } from './zoom';

export interface ViewProps {
  doc: DocumentInfo;
  version: number;
  citations: Citation[];
  isDoubtful: (c: Citation) => boolean;
  selected: Citation | null;
  /** The note of the selected citation, or the one just clicked. */
  note: Note | null;
  /** Where to go; a new object means going there again. */
  target: Target | null;
  selection: Range | null;
  /** The passage whose ends can be dragged, of the selected citation or highlight. */
  passage: Range | null;
  /** That passage is the text of `note`, and not of what cites it. */
  noteHeld?: boolean;
  /** What the search found and is being shown. */
  found: Range | null;
  showHighlights: boolean;
  /** The selected highlight. */
  marked: number | null;
  /** The highlights shown paler. */
  pale?: Set<number>;
  /** The theme and, in an EPUB, the letters. */
  look: Look;
  /** The comments of the highlights, and the one being written; absent in the second view. */
  comments?: CommentsShown;
  /** A second view: no text is selected in it, and where it was left is not remembered. `choosing`, a click chooses what is there, as in the first; `looking`, only notes answer. */
  quiet?: 'choosing' | 'looking';
  zoom: number;
  /** The page fills the column, whatever the zoom; only a PDF does it. */
  fit: boolean;
  /** Multiplies the zoom. */
  onZoom: (factor: number) => void;
  /** The zoom at which the page fills the column. */
  onFits: (zoom: number) => void;
  onPageChange: (page: number) => void;
  onSelection: (range: Range | null) => void;
  onResize: (range: Range) => void;
  /** The offset is null where there is no text; the point, in a PDF, tells what else is there. */
  onClick: (page: PageContent, offset: number | null, point?: Point) => void;
  /** The second press of a double click. False when it means nothing there, and then it is one more click. */
  onTwice?: () => boolean;
  /** A click where there is nothing of the book, as beside the page. */
  onAway?: () => void;
  /** Codes dragged from the window of codes were dropped on a highlight. */
  onCode?: (highlight: number, paths: string[]) => void;
  /** The selected highlight or citation is dragged to the board, unless Shift is held, which selects the text; absent when there is none. */
  onLift?: (e: React.DragEvent) => void;
  /** The view puts here what tells where it is now, or null while it has nothing to show. */
  here?: React.RefObject<(() => Target | null) | null>;
  /** The mouse draws a rectangle on a page, which is given in its points; only in a PDF. */
  cropping?: boolean;
  onCrop?: (page: number, box: Box) => void;
  /** The figure of a passage, being drawn: its edges can be dragged too. */
  area?: { page: number; box: Box } | null;
  /** The words of a PDF that were corrected, while its file does not have them yet. */
  corrected?: TextFix[];
  /** The crop whose edges can be dragged. */
  crop?: number | null;
  onReshape?: (box: Box) => void;
  /** The number of a note under the mouse, or null; absent in the second view. */
  onPeek?: (called: Called | null) => void;
}

export function DocumentView(props: ViewProps) {
  return props.doc.format === 'epub' ? <Chapter {...props} /> : <PdfPages {...props} />;
}

export const nameOf = (doc: DocumentInfo, page: PageInfo) => doc.outline.find((o) => o.page_num === page.page_num)?.title ?? tr`Parte ${page.page_num}`;

/** An EPUB has no pages, so it is shown a chapter at a time, as text. */
function Chapter(props: ViewProps) {
  const { doc, version, target, zoom, onZoom, onPageChange, look, quiet } = props;
  const [num, setNum] = useState(target?.place[0] || doc.pages[0].page_num);
  const content = usePage(doc.id, num, version);
  const box = useRef<HTMLDivElement>(null);
  const [enlarged, setEnlarged] = useState<Figure | null>(null);
  useEffect(() => { if (target && doc.pages[target.place[0] - 1]) setNum(target.place[0]); }, [target]);
  useEffect(() => { onPageChange(num); }, [num]);
  const went = useRef<unknown[]>([]);
  useLayoutEffect(() => {
    if (!content || content.page_num !== num || (went.current[0] === target && went.current[1] === num)) return;
    went.current = [target, num]; // the text may come again, with other highlights, and then nothing moves
    const offset = target?.place[0] === num ? target.place[1] : null;
    const spans = [...box.current!.querySelectorAll<HTMLElement>('[data-o]')];
    const there = offset == null ? null : spans.reverse().find((s) => Number(s.dataset.o) <= offset);
    const line = target?.down != null && offset != null ? lineAt(box.current!, offset) : null;
    if (line) box.current!.scrollTop += line.top - box.current!.getBoundingClientRect().top - target!.down! * box.current!.clientHeight;
    else if (there) there.scrollIntoView({ block: 'center' });
    else box.current!.scrollTop = 0;
  }, [target, content, num]);

  // The lines break in other places with another zoom or width, so what stays where it is is a paragraph, and how far down in it.
  const held = useRef<{ block: Element; part: number; y: number } | null>(null);
  const hold = (y: number) => {
    const top = box.current!.getBoundingClientRect().top + y;
    const block = [...box.current!.querySelectorAll('[data-block]')].find((b) => b.getBoundingClientRect().bottom > top);
    const rect = block?.getBoundingClientRect();
    held.current = block && rect ? { block, part: Math.max(0, top - rect.top) / rect.height, y: Math.max(y, rect.top - top + y) } : null;
  };
  const putBack = () => {
    const { block, part, y } = held.current ?? {};
    if (!block?.isConnected) return;
    const rect = block.getBoundingClientRect();
    box.current!.scrollTop += rect.top + part! * rect.height - box.current!.getBoundingClientRect().top - y!;
  };
  useWheelZoom(box, (factor, _, y) => { hold(y); onZoom(factor); });
  useLayoutEffect(putBack, [zoom, look.leading, look.width, look.font]);
  useEffect(() => {
    const el = box.current!;
    let [width, height] = [el.clientWidth, el.clientHeight];
    const observer = new ResizeObserver(() => {
      if (el.clientWidth === width && el.clientHeight === height) return;
      if (held.current && height) held.current.y *= el.clientHeight / height; // what was at a third of the height goes to a third of the new one
      [width, height] = [el.clientWidth, el.clientHeight];
      if (el.scrollTop) putBack();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const { here } = props;
    if (!here) return;
    here.current = () => {
      if (content?.page_num !== num) return null;
      const { top } = box.current!.getBoundingClientRect();
      const height = box.current!.clientHeight;
      const offset = letterAt(box.current!, top + height / 3);
      const line = offset == null ? null : lineAt(box.current!, offset);
      return line ? { place: [num, offset], down: (line.top - top) / height } : { place: [num, null] };
    };
    return () => { here.current = null; };
  });

  /** The first line on the screen, for the next time. */
  const timer = useRef(0);
  const leave = () => {
    clearTimeout(timer.current);
    if (quiet) return;
    timer.current = window.setTimeout(() => {
      if (!box.current) return;
      const { top, bottom } = box.current.getBoundingClientRect();
      const spans = [...box.current.querySelectorAll<HTMLElement>('[data-o]')];
      const span = spans.find((s) => s.getBoundingClientRect().bottom > (top + bottom) / 2) ?? spans.at(-1); // after the text there may be pictures
      if (span) leaveAt(doc.id, num, Number(span.dataset.o));
    }, 400);
  };

  const step = (by: number) => {
    const next = doc.pages[num - 1 + by];
    return <button className="btn" disabled={!next} onClick={() => setNum(next.page_num)} title={next && nameOf(doc, next)}>{by < 0 ? tr`Capítulo anterior` : tr`Próximo capítulo`}</button>;
  };
  return (<>
    <div ref={box} className="flex-1 min-h-0 overflow-auto [overflow-anchor:none] outline-none" tabIndex={0} aria-label={tr`Texto`} onScroll={() => { hold(box.current!.clientHeight / 3); leave(); }}
      onClick={(e) => { if (!(e.target as HTMLElement).closest('button, [data-words]') && getSelection()?.isCollapsed !== false) props.onAway?.(); }} style={{ ...THEMES[look.theme].text, containerType: 'size' }}>
      <div className="mx-auto px-6 py-6" style={{ fontSize: `${17 * zoom}px`, maxWidth: `${WIDTHS[look.width].rem * zoom}rem` }}>
        <div className="flex justify-between mb-6">{step(-1)}{step(1)}</div>
        {content?.page_num === num ? <Text {...props} content={content} box={box} onFigure={setEnlarged} /> : <Loading />}
        <div className="flex justify-between mt-8">{step(-1)}{step(1)}</div>
      </div>
    </div>
    {enlarged && <Enlarged doc={doc.id} figure={enlarged} onClose={() => { setEnlarged(null); box.current?.focus({ preventScroll: true }); }} />}
  </>);
}

interface Layer { start: number; end: number; mark?: number; className?: string; style?: React.CSSProperties; title?: string; chosen?: boolean; /** It can be dragged to the board. */ lift?: boolean }
const FORMATS: Record<string, React.CSSProperties> = { i: { fontStyle: 'italic' }, b: { fontWeight: 600 }, sup: { verticalAlign: 'super', fontSize: '0.7em' } };

/** The offset in the text of what is under the pointer, or null. */
function offsetAt(root: HTMLElement, x: number, y: number) {
  const caret = document.caretPositionFromPoint?.(x, y);
  const range = caret ? null : document.caretRangeFromPoint?.(x, y);
  const [node, at] = caret ? [caret.offsetNode, caret.offset] : [range?.startContainer, range?.startOffset ?? 0];
  const span = node?.nodeType === Node.TEXT_NODE && root.contains(node) && node.parentElement!.closest<HTMLElement>('[data-o]');
  return span ? Number(span.dataset.o) + at : null;
}

/** The line a letter of the text is in, on the screen. */
function lineAt(root: HTMLElement, offset: number) {
  const span = [...root.querySelectorAll<HTMLElement>('[data-o]')].findLast((s) => Number(s.dataset.o) <= offset);
  const node = span?.firstChild;
  if (!node) return null;
  const letter = document.createRange();
  const at = Math.min(offset - Number(span.dataset.o), node.textContent!.length - 1);
  letter.setStart(node, at);
  letter.setEnd(node, at + 1);
  return letter.getClientRects()[0] ?? null;
}

/** The offset of the first letter of the line at a height of the screen or, between two lines, of the next one. After all the text, where there may be pictures, it is the last letter. */
function letterAt(root: HTMLElement, y: number) {
  const spans = [...root.querySelectorAll<HTMLElement>('[data-o]')];
  const span = spans.find((s) => s.getBoundingClientRect().bottom > y) ?? spans.at(-1);
  const node = span?.firstChild;
  if (!node) return null;
  const upTo = document.createRange();
  upTo.setStart(node, 0);
  let [low, high] = [0, node.textContent!.length - 1];
  while (low < high) {
    const middle = (low + high) >> 1;
    upTo.setEnd(node, middle + 1);
    if (upTo.getBoundingClientRect().bottom > y) high = middle;
    else low = middle + 1;
  }
  return Number(span.dataset.o) + low;
}

/** The first and the last letter of a passage in this page, with their accents: the handles hang from them, and so go wherever the lines go. */
function endsOf(passage: Range | null, content: PageContent, note: Note | null) {
  const pieces = passage && note ? notePieces(note, passage, content) : piecesOf(passage, content);
  if (!pieces.length) return [];
  let start = pieces[0][0];
  let end = pieces[pieces.length - 1][1];
  while (/\s/.test(content.text[start])) start++;
  while (/\s/.test(content.text[end - 1])) end--;
  const first = content.text.slice(start, end).match(/^.\p{M}*/su)![0].length;
  const last = content.text.slice(start, end).match(/.\p{M}*$/su)![0].length;
  return ([[0, start, start + first], [1, end - last, end]] as const).filter(([which]) => passage![which][0] === content.page_num);
}

function Text({ content, box, doc, onFigure, citations, isDoubtful, selected, note, selection, passage: chosen, noteHeld, found, showHighlights, marked, pale, look, quiet, comments, onSelection, onResize, onClick, onTwice, onAway, onCode, onLift, onPeek }: ViewProps & { content: PageContent; box: React.RefObject<HTMLDivElement | null>; onFigure: (figure: Figure) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const [resizing, setResizing] = useState<Range | null>(null);
  const passage = resizing ?? chosen;
  const hue = noteHeld ? COLOURS.note : marked ? COLOURS.marker : COLOURS.passage;
  const ends = useMemo(() => (selection ? [] : endsOf(passage, content, noteHeld ? note : null)), [selection, passage, content, noteHeld, note]);
  const programTheme = useTheme();
  const light = THEMES[look.theme].text ? THEMES[look.theme].light : isLight(programTheme); // the original has the colours of the program
  const [codeOver, codeDrop] = useCodeDrop((e) => {
    const span = showHighlights && (e.target as HTMLElement).closest<HTMLElement>('[data-o]');
    return span ? highlightToCode(content, marked, Number(span.dataset.o)) : null;
  }, onCode);
  const layers = useMemo(() => {
    const all: Layer[] = [];
    const add = (range: Range | null, style: React.CSSProperties, more: Partial<Layer> = {}) => {
      for (const [start, end] of piecesOf(range, content)) all.push({ start, end, style, ...more });
    };
    for (const [start, end, kind] of content.format!.marks) if (FORMATS[kind]) all.push({ start, end, style: FORMATS[kind] });
    if (showHighlights) for (const h of content.highlights) if (h.start != null) {
      all.push({ start: h.start, end: h.end!, mark: h.id, lift: h.id === marked, title: h.comment, style: {
        ...(h.kind === 'underline' ? { boxShadow: `inset 0 -3px ${h.color}${pale?.has(h.id) ? '66' : ''}` } : { background: `${h.color}${pale?.has(h.id) ? (light ? '33' : '26') : light ? '77' : '55'}` }), cursor: quiet === 'looking' ? undefined : 'pointer',
      } });
    }
    for (const c of citations) if (c.id !== selected?.id) add(passageOf(c), { borderBottom: `1px ${isDoubtful(c) ? 'dashed' : 'solid'} ${COLOURS.passage}99` });
    // Lines above and below, and not a box around each piece of the text it is cut in.
    const mine = showHighlights && content.highlights.find((h) => h.id === marked && h.start != null);
    if (mine) all.push({ start: mine.start!, end: mine.end!, style: { borderTop: `2px solid ${COLOURS.marker}`, borderBottom: `2px solid ${COLOURS.marker}` } });
    const coded = content.highlights.find((h) => h.id === codeOver && h.start != null);
    if (coded) all.push({ start: coded.start!, end: coded.end!, style: { borderTop: '2px solid #2370cd', borderBottom: '2px solid #2370cd' } });
    // Each note is a piece of its own, so that a click in it is not taken for one on what comes before it in the line.
    for (const n of content.notes) for (const part of n.parts) {
      const its = onPage(part, content);
      if (its) all.push({ start: its[0], end: its[1], style: { cursor: 'pointer' } });
    }
    for (const n of content.notes) add(markerOf(n), { color: 'var(--color-accent)', cursor: 'pointer' });
    const cited = selected && passageOf(selected);
    if (noteHeld) add(cited, { background: `${COLOURS.passage}66` }, { lift: true });
    else add(resizing ?? cited, { background: `${hue}66` }, { lift: !marked });
    if (note) {
      add(markerOf(note), { background: COLOURS.marker, color: '#fff' });
      const style = { background: `${COLOURS.note}55` };
      if (noteHeld && resizing) for (const [start, end] of notePieces(note, resizing, content)) all.push({ start, end, style });
      else for (const part of note.parts) add(part, style);
    }
    add(found, { background: light ? '#7fd1ff' : '#ffffff', color: '#000' });
    add(selection, { background: '#7c5cff88' }, { chosen: true });
    return all;
  }, [content, citations, isDoubtful, selected, resizing, hue, note, noteHeld, selection, found, showHighlights, marked, pale, codeOver, light, quiet]);

  // Where the commented passages are, which changes whenever the lines break in other places.
  const [spots, setSpots] = useState<{ all: Spot[]; width: number; height: number; room: number }>({ all: [], width: 0, height: 0, room: 0 });
  const measure = useRef(() => {});
  measure.current = () => {
    if (!comments || !root.current || !box.current) return; // the chapter may have just gone away or, with its text already here, come before the column
    const page = root.current.getBoundingClientRect();
    const spot = (mark: Spot['mark'], start: number, end: number): Spot[] => {
      const [first, last] = [lineAt(root.current!, start), lineAt(root.current!, end - 1)];
      return first && last ? [{ mark, x: 0, y: first.top - page.top, bottom: last.bottom - page.top }] : [];
    };
    const all = content.highlights.flatMap((h) => {
      const mark = comments.marks.get(h.id);
      return mark && h.start != null && (mark.comment.trim() || comments.writing?.id === h.id) ? spot(mark, h.start, h.end!) : [];
    });
    const [start, end] = comments.writing?.range ?? [];
    if (start?.[0] === content.page_num) all.push(...spot(null, start[1], end![1]));
    const area = box.current!.getBoundingClientRect();
    setSpots({ all, width: page.width, height: page.height, room: area.left + box.current!.clientWidth - page.right });
  };
  useLayoutEffect(() => measure.current(), [content, comments?.marks, comments?.writing]);
  useEffect(() => {
    const observer = new ResizeObserver(() => measure.current());
    observer.observe(root.current!); // its height tells of the zoom and the letters, and the column of the width that is free
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  /** What the browser has selected, as places of the document and in whole words. */
  const read = () => {
    const s = getSelection();
    if (!s?.rangeCount || s.isCollapsed || !root.current!.contains(s.anchorNode) || !root.current!.contains(s.focusNode)) return null;
    const range = s.getRangeAt(0);
    const place = (node: Node, offset: number) => {
      const inside = node.nodeType === Node.TEXT_NODE && node.parentElement!.closest<HTMLElement>('[data-o]');
      if (inside) return Number(inside.dataset.o) + offset;
      const point = document.createRange(); // beside a picture, or between two paragraphs: it is where the text goes on
      point.setStart(node, offset);
      const next = [...root.current!.querySelectorAll<HTMLElement>('[data-o]')].find((s) => point.comparePoint(s, 0) >= 0);
      return next ? Number(next.dataset.o) : content.text.length;
    };
    let a = place(range.startContainer, range.startOffset);
    let b = place(range.endContainer, range.endOffset);
    while (a < b && /\s/.test(content.text[a])) a++;
    while (b > a && /\s/.test(content.text[b - 1])) b--;
    while (a > 0 && /\S/.test(content.text[a - 1])) a--;
    while (b < content.text.length && /[\p{L}\p{N}]/u.test(content.text[b])) b++;
    return a < b ? ([[content.page_num, a], [content.page_num, b]] as Range) : null;
  };

  // Dragging one of the ends of the passage. The pointer is caught by the text, as the handle goes from one letter to another.
  const drag = useRef<{ from: Range; edge: 0 | 1; x: number; y: number; moved: boolean } | null>(null);
  const dragged = useRef(false);
  const twice = useTwice();
  const down = (e: React.PointerEvent) => {
    const edge = (e.target as HTMLElement).dataset.edge;
    dragged.current = !!edge;
    if (e.button) return;
    if (!edge && twice(e) && onTwice?.()) return void (dragged.current = true); // the browser would select a word
    const lifted = e.shiftKey && (e.target as HTMLElement).closest<HTMLElement>('[draggable=true]');
    if (lifted) {
      lifted.draggable = false;
      addEventListener('pointerup', () => { lifted.draggable = true; }, { once: true });
    }
    if (!edge || !passage) return;
    drag.current = { from: passage, edge: Number(edge) as 0 | 1, x: e.clientX, y: e.clientY, moved: false };
    root.current!.setPointerCapture(e.pointerId);
    box.current!.focus({ preventScroll: true });
  };
  const move = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) {
      const span = !e.buttons && (e.target as HTMLElement).closest<HTMLElement>('[data-o]');
      const called = span && calledAt(content, Number(span.dataset.o));
      const at = called && span.getBoundingClientRect();
      onPeek?.(called && at ? { note: called, box: { left: at.left, top: at.top, bottom: at.bottom } } : null);
    }
    if (!d || (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4)) return;
    d.moved = true;
    const rect = box.current!.getBoundingClientRect();
    if (e.clientY > rect.bottom - 30) box.current!.scrollTop += 12;
    if (e.clientY < rect.top + 30) box.current!.scrollTop -= 12;
    const offset = offsetAt(root.current!, e.clientX, e.clientY);
    const word = offset == null ? null : wordIn(content, offset);
    if (!word) return;
    const next: Range = d.edge ? [d.from[0], [content.page_num, word[1]]] : [[content.page_num, word[0]], d.from[1]];
    if (before(next[0], next[1])) setResizing((now) => (String(now) === String(next) ? now : next));
  };
  const drop = () => {
    if (drag.current && resizing && String(resizing) !== String(drag.current.from)) onResize(resizing);
    drag.current = null;
    setResizing(null);
  };

  const up = (e: React.MouseEvent) => {
    if (dragged.current) return void (dragged.current = false);
    if (quiet && getSelection()?.isCollapsed === false) return; // left to the browser, which copies it
    const range = read();
    onSelection(range);
    if (range) return getSelection()!.removeAllRanges();
    const span = (e.target as HTMLElement).closest<HTMLElement>('[data-o]');
    if (span) onClick(content, Number(span.dataset.o));
    else if (!(e.target as HTMLElement).closest('button')) onAway?.(); // between two paragraphs, and not a figure
  };

  const kindAt = (start: number, end: number) => content.format!.marks.find(([a, b, kind]) => (kind === 'h' || kind === 'quote') && a <= start && end <= b)?.[2];
  const figure = (f: Figure) => <FigureBox key={`f${content.pictures!.indexOf(f)}`} doc={doc.id} figure={f} light={!!light} onOpen={() => onFigure(f)} />;
  const large = content.pictures?.filter((f) => !f.inline) ?? [];
  let offset = 0;
  return (
    <div className="relative" data-words>
    <div ref={root} className="wrap-anywhere" onMouseUp={up} onMouseDown={(e) => { if (dragged.current) e.preventDefault(); }}
      onDragStart={onLift} onPointerDown={down} onPointerMove={move} onPointerUp={drop} onPointerLeave={() => onPeek?.(null)} onPointerCancel={() => { drag.current = null; setResizing(null); }} {...codeDrop} style={{ fontFamily: FONTS[look.font].family, lineHeight: LEADINGS[look.leading].height }}>
      {content.text.split('\n').map((line) => {
        const start = offset;
        const end = start + line.length;
        offset = end + 1;
        const on = layers.filter((l) => l.start < end && l.end > start);
        const breaks = content.format!.breaks.filter(([o]) => o >= start && o < end);
        const inside = content.pictures?.filter((f) => f.inline && f.at >= start && f.at <= end) ?? [];
        const cuts = [...new Set([start, end, ...on.flatMap((l) => [l.start, l.end]), ...breaks.map(([o]) => o), ...inside.map((f) => f.at), ...ends.flatMap(([, a, b]) => [a, b])].filter((c) => c >= start && c <= end))].sort((a, b) => a - b);
        const kind = kindAt(start, end);
        const Tag = kind === 'h' ? 'h2' : 'p';
        return (
          <Fragment key={start}>
          {large.filter((f) => f.at === start && start < content.text.length).map(figure)}
          <Tag data-block className={kind === 'h' ? 'text-[1.25em] font-semibold mt-6 mb-3' : `mb-3 ${kind === 'quote' ? 'ml-6 text-[0.95em]' : ''}`}>
            {cuts.slice(0, -1).map((a, i) => {
              const over = on.filter((l) => l.start <= a && l.end >= cuts[i + 1]);
              const begins = over.flatMap((l) => (l.mark && l.start === a ? [l.mark] : [])).join(' ');
              const label = breaks.find(([o]) => o === a)?.[1];
              return (
                <span key={a}>
                  {inside.filter((f) => f.at === a).map(figure)}
                  {label && <span className="text-xs text-muted select-none mx-1 border border-line rounded px-1" title={tr`Começo da página impressa`}>p. {label}</span>}
                  <span className={ends.some(([, start]) => start === a) ? 'relative' : undefined}>
                    <span data-o={a} draggable={(!!onLift && over.some((l) => l.lift)) || undefined} data-chosen={over.some((l) => l.chosen) || undefined} data-mark={begins || undefined} title={over.find((l) => l.title)?.title} style={Object.assign({}, ...over.map((l) => l.style))}>{content.text.slice(a, cuts[i + 1])}</span>
                    {ends.map(([which, start]) => start === a && <Edge key={which} which={which} hue={hue} held={!!resizing} ofNote={noteHeld} />)}
                  </span>
                </span>
              );
            })}
            {inside.filter((f) => f.at === end).map(figure)}
          </Tag>
          </Fragment>
        );
      })}
      {large.filter((f) => f.at >= content.text.length).map(figure)}
    </div>
    {comments && <Comments spots={spots.all} width={spots.width} height={spots.height} room={spots.room} scroller={box} on={comments} marked={marked} />}
    </div>
  );
}

/** The handle at one end of the passage, as in `PdfPages`. While it is dragged it lets the pointer through, to the text under it. */
function Edge({ which, hue, held, ofNote }: { which: 0 | 1; hue: string; held: boolean; ofNote?: boolean }) {
  return (
    <span data-edge={which} title={edgeTitle(which, ofNote)}
      className={`absolute z-10 -inset-y-1 w-4 cursor-ew-resize touch-none select-none ${which ? '-right-2' : '-left-2'} ${held ? 'pointer-events-none' : ''}`}>
      <span className="absolute left-[7px] inset-y-0 w-0.5 pointer-events-none" style={{ background: hue }} />
      <span className={`absolute left-1 w-2 h-2 rounded-full pointer-events-none ${which ? '-bottom-1' : '-top-1'}`} style={{ background: hue }} />
    </span>
  );
}
