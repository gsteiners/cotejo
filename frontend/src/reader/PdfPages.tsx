import { CSSProperties, PointerEvent, RefObject, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useCodeDrop } from '../codes/drop';
import { tr } from '../lang';
import type { Box, Note, PageInfo } from '../types';
import { THEMES } from './Appearance';
import { Comments, Spot } from './Comments';
import type { ViewProps } from './DocumentView';
import { Line, Turn } from './line';
import { COLOURS, Point, Range, boxesOf, calledAt, highlightToCode, highlightsAt, leaveAt, loadPage, markerOf, notePieces, offsetIn, onPage, order, pageNow, passageOf, piecesOf, usePage, useTwice, whatIsAt, wordAt } from './text';
import { MAX, MIN, clampZoom, useWheelZoom } from './zoom';

const GAP = 12;
const MARGIN = 16;
const COLUMN = 860; // at 100% a page is never wider than this
const DRAWN = 3200; // the server draws no wider
/** In points: Zotero cannot take hold of a smaller crop. */
export const LEAST = 10;
/** Which sides of a crop each of its handles moves: left, top, right and bottom. */
const GRIPS: Record<string, { sides: number[]; cursor: string }> = {
  nw: { sides: [0, 1], cursor: 'nwse-resize' }, n: { sides: [1], cursor: 'ns-resize' }, ne: { sides: [2, 1], cursor: 'nesw-resize' }, e: { sides: [2], cursor: 'ew-resize' },
  se: { sides: [2, 3], cursor: 'nwse-resize' }, s: { sides: [3], cursor: 'ns-resize' }, sw: { sides: [0, 3], cursor: 'nesw-resize' }, w: { sides: [0], cursor: 'ew-resize' },
};
interface Frame { page: number; box: Box }
export const edgeTitle = (which: 0 | 1, ofNote?: boolean) => (ofNote ? (which ? tr`Arraste para mudar o fim da nota` : tr`Arraste para mudar o começo da nota`) : which ? tr`Arraste para mudar o fim do trecho` : tr`Arraste para mudar o começo do trecho`);
/** Of both views, as it is one server that draws. */
const line = new Line();
/** The images that already came, by their address: the server keeps them for a while (`drawing.py`), so they do not go to the line again. */
const came = new Set<string>();
/** The left edge of the pages in a column this wide. */
const leftOf = (width: number, room: number) => Math.max(MARGIN, (room - width) / 2);

/** The pages of a PDF, one under the other. Only those near the screen exist, so a long book costs no more than a short one. */
export function PdfPages(props: ViewProps) {
  const { doc, version, target, passage, selection, zoom, fit, onZoom, onFits, onPageChange, onSelection, onResize, onClick } = props;
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [resizing, setResizing] = useState<Range | null>(null);
  /** The rectangle being drawn, or the crop whose edges are being moved. */
  const [frame, setFrame] = useState<Frame | null>(null);
  const framing = useRef<{ sheet: HTMLElement; page: number; from: Point; box?: Box; sides?: number[] } | null>(null);

  useLayoutEffect(() => {
    const el = box.current!;
    const observer = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const base = Math.max(1, Math.min(size.width - 2 * MARGIN, COLUMN));
  const fits = size.width ? clampZoom((size.width - 2 * MARGIN) / base) : 1;
  useLayoutEffect(() => onFits(fits), [fits]);
  const width = Math.max(200, base * (fit ? fits : zoom));

  // Everything in a page grows with its width, and the gaps do not: so where each page starts is known at any width.
  const starts = useMemo(() => {
    let sum = 0;
    return [...doc.pages.map((p) => { const at = sum; sum += p.height / p.width; return at; }), sum];
  }, [doc]);
  const topOf = (page: number, w = width) => GAP * (page + 1) + starts[page] * w;
  const pageAt = (y: number, w = width) => Math.max(0, Math.min(doc.pages.length - 1, starts.findLastIndex((_, i) => topOf(i, w) <= y)));
  const total = topOf(doc.pages.length);

  /** What is on the screen, and the width of the page and the size of the column it was worked out for. */
  const [view, setView] = useState({ top: 0, left: 0, width: 0, room: 0, height: 0 });
  /** Where the wheel turned: what is under the pointer stays there. */
  const pointer = useRef<{ x: number; y: number; top: number; left: number } | null>(null);
  // Worked out before drawing, or for a moment the pages of another part of the book would be drawn, and asked of the server.
  if (size.width && (view.width !== width || view.room !== size.width || view.height !== size.height)) {
    const { x, y, top, left } = pointer.current ?? { ...view, x: view.room / 2, y: view.height / 3 };
    const line = pointer.current ? y : size.height / 3; // where what was at `y` will be
    const grown = width / view.width;
    const page = pageAt(top + y, view.width);
    setView({
      width, room: size.width, height: size.height,
      top: view.width && top ? Math.max(0, Math.min(total - size.height, topOf(page) + (top + y - topOf(page, view.width)) * grown - line)) : 0,
      left: view.width ? Math.max(0, Math.min(width + 2 * MARGIN - size.width, leftOf(width, size.width) + (left + x - leftOf(view.width, view.room)) * grown - (pointer.current ? x : size.width / 2))) : 0,
    });
  }
  /** The sizes of what is on the page now, which may be ahead of a `view` still to be drawn, or behind it. */
  const laid = useRef({ width: 0, room: 0, height: 0 });
  useLayoutEffect(() => {
    laid.current = { width: view.width, room: view.room, height: view.height };
    box.current!.scrollTop = view.top;
    box.current!.scrollLeft = view.left;
    pointer.current = null;
  }, [view.width, view.room, view.height]);
  const { top } = view;
  /** A height only means something with the width it was seen at, so they always go together. */
  const look = () => {
    const seen = { top: box.current!.scrollTop, left: box.current!.scrollLeft, ...laid.current };
    setView((v) => (v.top === seen.top && v.left === seen.left && v.width === seen.width && v.room === seen.room && v.height === seen.height ? v : seen));
  };
  useWheelZoom(box, (factor, x, y) => {
    if (factor > 1 ? width >= base * MAX : width <= base * MIN) return;
    pointer.current = { x, y, top: box.current!.scrollTop, left: box.current!.scrollLeft };
    onZoom(factor);
  });

  /** Brings a height in a page to the screen. The text of the page may take a while, and the width change meanwhile. */
  const goTo = useRef<(page: number, y: number) => void>(() => {});
  goTo.current = (page, y) => {
    box.current!.scrollTop = topOf(page - 1) + (y * width) / doc.pages[page - 1].width - (y ? size.height / 3 : GAP);
    look();
  };
  useEffect(() => {
    if (!target || !size.width) return;
    let mine = true;
    const [page, offset] = target.place;
    if (!doc.pages[page - 1]) return;
    if (target.y != null) goTo.current(page, target.y);
    else {
      goTo.current(page, 0);
      if (offset != null) loadPage(doc.id, page, version).then((p) => {
        const word = p.words.find((w) => w[1] > offset);
        if (mine && word) goTo.current(page, word[3]);
      }, () => {});
    }
    return () => { mine = false; };
  }, [target, !size.width]);

  // While the zoom changes the pages are stretched as they are, and drawn again only when it stops.
  const [drawn, setDrawn] = useState(0);
  useEffect(() => {
    if (!size.width) return;
    const timer = setTimeout(() => setDrawn(width), drawn ? 180 : 0);
    return () => clearTimeout(timer);
  }, [width, !size.width]);
  const pixels = Math.min(DRAWN, Math.ceil(((drawn || width) * devicePixelRatio) / 200) * 200);

  const first = pageAt(top - size.height);
  const last = pageAt(top + 2 * size.height);
  const current = pageAt(top + size.height / 3);
  useEffect(() => { line.turn(); onPageChange(current + 1); }, [current]);

  useEffect(() => {
    if (!size.height || props.quiet) return;
    const timer = setTimeout(() => leaveAt(doc.id, current + 1, Math.max(1, ((top + size.height / 3 - topOf(current)) * doc.pages[current].width) / width)), 400);
    return () => clearTimeout(timer);
  }, [top]);

  // What is on the screen may be ahead of `view`, so it is read from the page, with the sizes it was laid with.
  useLayoutEffect(() => {
    const { here } = props;
    if (!here) return;
    here.current = () => {
      const { width, height } = laid.current;
      if (!width) return null;
      const line = box.current!.scrollTop + height / 3;
      const page = pageAt(line, width);
      return { place: [page + 1, null], y: Math.max(0.01, ((line - topOf(page, width)) * doc.pages[page].width) / width) };
    };
    return () => { here.current = null; };
  });

  const sheetAt = (e: { clientX: number; clientY: number }) => document.elementsFromPoint(e.clientX, e.clientY).find((el) => el instanceof HTMLElement && el.dataset.page) as HTMLElement | undefined;
  /** The page under the pointer, and where on it. */
  const pointAt = (e: { clientX: number; clientY: number }) => {
    const sheet = sheetAt(e);
    const content = sheet && pageNow(doc.id, Number(sheet.dataset.page), version);
    if (!content) return null;
    const rect = sheet.getBoundingClientRect();
    const scale = rect.width / doc.pages[content.page_num - 1].width;
    return { content, rect, scale, point: [(e.clientX - rect.left) / scale, (e.clientY - rect.top) / scale] as Point };
  };
  /** The word under the pointer, whichever page it is on. */
  const at = (e: { clientX: number; clientY: number }, reach = 60) => {
    const there = pointAt(e);
    if (!there) return null;
    const { content } = there;
    const word = wordAt(content, ...there.point, reach);
    return word && { content, offset: offsetIn(content, word, there.point[0]), range: [[content.page_num, word[0]], [content.page_num, word[1]]] as Range };
  };

  const [codeOver, codeDrop] = useCodeDrop((e) => {
    const there = props.showHighlights ? pointAt(e) : null;
    return there && highlightToCode(there.content, props.marked, at(e, 4)?.range[0][1] ?? null, there.point);
  }, props.onCode);

  const drag = useRef<{ from: Range; x: number; y: number; moved: boolean; edge?: 0 | 1; /** On what can be dragged to the board, which the browser does. */ lift?: boolean } | null>(null);
  /** Tells which note is called where the mouse is. */
  const peek = (there: ReturnType<typeof pointAt>, offset?: number) => {
    const note = there && offset != null && calledAt(there.content, offset);
    const [number] = note ? boxesOf(there.content, [offset, note.marker_end]) : [];
    if (!note || !number) return props.onPeek?.(null);
    const { rect, scale } = there;
    props.onPeek?.({ note, box: { left: rect.left + number[0] * scale, top: rect.top + number[1] * scale, bottom: rect.top + number[3] * scale } });
  };
  /** Where the pointer is on a page, or the closest place on it. */
  const within = (sheet: HTMLElement, e: { clientX: number; clientY: number }): Point | null => {
    const rect = sheet.getBoundingClientRect();
    const info = doc.pages[Number(sheet.dataset.page) - 1];
    if (!rect.width) return null; // so much was scrolled that it is not drawn any more
    const place = (at: number, most: number) => Math.max(0, Math.min(most, (at * info.width) / rect.width));
    return [place(e.clientX - rect.left, info.width), place(e.clientY - rect.top, info.height)];
  };
  /** Begins to draw a rectangle, or to move the edges of a crop. */
  const beginFrame = (e: PointerEvent) => {
    const grip = GRIPS[(e.target as HTMLElement).dataset.grip ?? ''];
    const sheet = grip || props.cropping ? sheetAt(e) : undefined;
    const from = sheet && within(sheet, e);
    if (!from) return !!props.cropping;
    const page = Number(sheet.dataset.page);
    const its = grip && (props.area?.box ?? pageNow(doc.id, page, version)?.highlights.find((h) => h.id === props.crop)?.boxes?.[0]);
    if (grip && !its) return true;
    framing.current = { sheet, page, from, box: its || undefined, sides: grip?.sides };
    window.getSelection()?.removeAllRanges();
    box.current!.setPointerCapture(e.pointerId);
    return true;
  };
  const moveFrame = (e: PointerEvent) => {
    const { sheet, page, from, box: was, sides } = framing.current!;
    scrollNear(e);
    const to = within(sheet, e);
    if (!to) return;
    if (!was || !sides) return setFrame({ page, box: [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])] });
    const { width, height } = doc.pages[page - 1];
    const next = [...was] as Box;
    for (const side of sides) {
      const axis = side % 2;
      const moved = was[side] + to[axis] - from[axis];
      next[side] = side < 2 ? Math.max(0, Math.min(was[side + 2] - LEAST, moved)) : Math.min(axis ? height : width, Math.max(was[side - 2] + LEAST, moved));
    }
    setFrame({ page, box: next });
  };
  const endFrame = () => {
    const { sides } = framing.current!;
    framing.current = null;
    setFrame(null);
    if (frame) (sides ? props.onReshape?.(frame.box) : props.onCrop?.(frame.page, frame.box));
  };
  const dropFrame = () => { framing.current = null; setFrame(null); };
  useEffect(() => {
    box.current!.style.cursor = props.cropping ? 'crosshair' : '';
    if (!props.cropping) dropFrame();
  }, [props.cropping]);
  /** Near the edge of the screen, what is being dragged brings the rest of the page. */
  const scrollNear = (e: PointerEvent) => {
    const rect = box.current!.getBoundingClientRect();
    if (e.clientY > rect.bottom - 30) box.current!.scrollTop += 12;
    if (e.clientY < rect.top + 30) box.current!.scrollTop -= 12;
  };
  const twice = useTwice();
  const down = (e: PointerEvent) => {
    if (e.button) return;
    props.onPeek?.(null);
    if (beginFrame(e)) return;
    const { edge, lift } = (e.target as HTMLElement).dataset;
    if (!edge && twice(e) && props.onTwice?.()) return;
    if (lift && !e.shiftKey) return void (drag.current = { from: [[0, 0], [0, 0]], x: e.clientX, y: e.clientY, moved: false, lift: true });
    const word = at(e);
    if (edge && passage) drag.current = { from: passage, x: e.clientX, y: e.clientY, moved: false, edge: Number(edge) as 0 | 1 };
    else if (word) drag.current = { from: word.range, x: e.clientX, y: e.clientY, moved: false };
    else {
      onSelection(null);
      const there = pointAt(e); // a page without text still has drawings and images
      if (there) onClick(there.content, null, there.point);
      else if (!sheetAt(e) && e.clientX < box.current!.getBoundingClientRect().left + box.current!.clientWidth) props.onAway?.(); // and not the scroll bar
      return;
    }
    box.current!.setPointerCapture(e.pointerId);
  };
  const move = (e: PointerEvent) => {
    if (framing.current) return moveFrame(e);
    if (props.cropping) return;
    const d = drag.current;
    if (!d) {
      const word = at(e, 4);
      const there = pointAt(e);
      peek(there, word?.offset);
      const onMark = there && props.showHighlights && props.quiet !== 'looking' && highlightsAt(there.content, word?.offset ?? null, there.point).length;
      box.current!.style.cursor = onMark ? 'pointer' : word ? (whatIsAt(word.content, word.offset, props.citations) ? 'pointer' : props.quiet ? '' : 'text') : '';
      return;
    }
    if (d.lift || (props.quiet && d.edge === undefined)) return;
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) return;
    d.moved = true;
    scrollNear(e);
    const word = at(e);
    if (!word) return;
    if (d.edge === undefined) onSelection(order(d.from, word.range));
    else {
      const next: Range = d.edge ? [d.from[0], word.range[1]] : [word.range[0], d.from[1]];
      if (next[0][0] < next[1][0] || (next[0][0] === next[1][0] && next[0][1] < next[1][1])) setResizing(next);
    }
  };
  const up = (e: PointerEvent) => {
    if (framing.current) return endFrame();
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.edge !== undefined) {
      if (resizing && String(resizing) !== String(d.from)) onResize(resizing);
      setResizing(null);
    } else if (!d.moved) {
      onSelection(null);
      const word = at(e, 4);
      const there = pointAt(e);
      if (there) onClick(there.content, word?.offset ?? null, there.point);
    }
  };

  return (
    <div ref={box} className={`flex-1 min-h-0 overflow-auto [scrollbar-gutter:stable] relative select-none outline-none${props.cropping ? ' touch-none' : ''}`} tabIndex={0} aria-label={tr`Páginas`} onScroll={look} style={{ background: THEMES[props.look.theme].desk }}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; setResizing(null); dropFrame(); }} onPointerLeave={() => props.onPeek?.(null)} {...codeDrop}>
      <div style={{ height: total, width: Math.max(width + 2 * MARGIN, size.width) }}>
        {size.width > 0 && doc.pages.slice(first, last + 1).map((p, i) => (
          <Sheet key={p.page_num} {...props} info={p} width={width} left={leftOf(width, size.width)} room={size.width - leftOf(width, size.width) - width} scroller={box} pixels={pixels} top={topOf(first + i)} onScreen={topOf(first + i) < top + size.height && topOf(first + i + 1) - GAP > top} after={first + i - current} resizing={resizing} frame={frame?.page === p.page_num ? frame.box : null} selection={selection} codeOver={codeOver} />
        ))}
      </div>
    </div>
  );
}

/** The address of the image of a page when its turn to be drawn comes, and what to call when it came or failed. Until then it is the one of before, at another size. */
export function useDrawn(address: string, turn: Turn, queue = line): [string | null, (well: boolean) => void] {
  const [drawn, setDrawn] = useState<string | null>(null);
  const asked = useRef<ReturnType<Line['ask']> | null>(null);
  const done = useRef(() => {});
  useEffect(() => {
    if (came.has(address)) return setDrawn(address);
    const mine = queue.ask(turn, (end) => { done.current = end; setDrawn(address); });
    asked.current = mine;
    return () => { asked.current = null; mine.leave(); };
  }, [address]);
  useEffect(() => asked.current?.move(turn), [turn.onScreen, turn.after]);
  return [came.has(address) ? address : drawn, (well) => { if (well && drawn) came.add(drawn); done.current(); }];
}

function Sheet({ doc, version, info, width, top, left, room, scroller, pixels, onScreen, after, citations, isDoubtful, selected, note, selection, found, resizing, frame, cropping, crop, area, onLift, showHighlights, marked, pale, codeOver, passage: chosen, noteHeld, look, comments, corrected }:
  ViewProps & { info: PageInfo; width: number; top: number; left: number; room: number; scroller: RefObject<HTMLElement | null>; pixels: number; onScreen: boolean; after: number; resizing: Range | null; frame: Box | null; codeOver: number | null }) {
  const content = usePage(doc.id, info.page_num, version);
  const [drawn, onDrawn] = useDrawn(api.pageImage(doc.id, info.page_num, pixels), { onScreen, after });
  const [failed, setFailed] = useState<string | null>(null);
  const scale = width / info.width;
  const theme = THEMES[look.theme];
  const passage = resizing ?? chosen;
  const edges = crop ? content?.highlights.find((h) => h.id === crop)?.boxes?.[0] : undefined;
  const hue = noteHeld ? COLOURS.note : marked ? COLOURS.marker : COLOURS.passage;
  const cited = selected && passageOf(selected);
  /** What can be dragged to the board. */
  const lifted = !onLift || cropping || selection || !content ? [] : marked ? (showHighlights && content.highlights.find((h) => h.id === marked)?.boxes) || [] : piecesOf(cited, content).flatMap((part) => boxesOf(content, part));
  const here = useMemo(() => (content ? citations.filter((c) => onPage(passageOf(c), content)) : []), [content, citations]);

  const spots = useMemo(() => {
    if (!comments || !content) return [];
    const spot = (mark: Spot['mark'], boxes: number[][]): Spot => ({ mark, x: boxes[boxes.length - 1][0] * scale, y: boxes[0][1] * scale, bottom: boxes[boxes.length - 1][3] * scale });
    // One that goes on to the next page has its comment where it begins.
    const all = content.highlights.flatMap((h) => { const mark = comments.marks.get(h.id); return mark && h.boxes?.length && mark.page_num === content.page_num ? [spot(mark, h.boxes)] : []; });
    const range = comments.writing?.range;
    const lines = range?.[0][0] === content.page_num ? piecesOf(range, content).flatMap((part) => boxesOf(content, part)) : [];
    return lines.length ? [...all, spot(null, lines)] : all;
  }, [content, comments?.marks, comments?.writing, scale]);

  const cover = (range: Range | null | undefined, className: string, style: object, id = '', of: Note | null = null) => {
    if (!content || !range) return null;
    return (of ? notePieces(of, range, content) : piecesOf(range, content)).flatMap((part) => boxesOf(content, part)).map((b, i) => <Cover key={`${id}${i}`} box={b} scale={scale} className={className} style={style} chosen={id === 's'} />);
  };
  const edge = (which: 0 | 1) => {
    const part = content && passage ? onPage(passage, content) : null;
    if (!part || passage![which][0] !== info.page_num) return null;
    const lines = (noteHeld && note ? notePieces(note, passage!, content!) : piecesOf(passage, content!)).flatMap((piece) => boxesOf(content!, piece));
    const b = which ? lines[lines.length - 1] : lines[0];
    if (!b) return null;
    return (
      <div data-edge={which} title={edgeTitle(which, noteHeld)} className="absolute z-10 cursor-ew-resize touch-none"
        style={{ left: b[which ? 2 : 0] * scale - 8, top: b[1] * scale - 4, width: 16, height: (b[3] - b[1]) * scale + 8 }}>
        <span className="absolute left-[7px] inset-y-0 w-0.5 pointer-events-none" style={{ background: hue }} />
        <span className="absolute left-1 w-2 h-2 rounded-full pointer-events-none" style={{ background: hue, [which ? 'bottom' : 'top']: -4 }} />
      </div>
    );
  };
  return (
    <div data-page={info.page_num} className="absolute shadow-lg" style={{ top, left, width, height: info.height * scale, background: theme.paper, '--blend': theme.blend } as CSSProperties}>
      {failed && failed === drawn ? <p className="p-6" style={{ color: theme.ink }}>{tr`Não consegui desenhar esta página.`}</p>
        : drawn && <img src={drawn} alt={tr`Página ${info.printed_page || info.page_num}`} draggable={false} className="w-full h-full" style={theme.image} onLoad={() => onDrawn(true)} onError={() => { setFailed(drawn); onDrawn(false); }} />}
      {showHighlights && content?.highlights.map((h) => h.boxes?.map((b, i) => (
        <Cover key={`h${h.id}-${i}`} mark={i ? undefined : h.id} box={b} scale={scale} className={h.id === codeOver ? 'outline-3 outline-offset-1 outline-[#2370cd]' : h.id === marked ? 'outline-2 outline-offset-1 outline-[#e76624]' : ''}
          style={h.kind === 'underline' ? { borderBottom: `2px solid ${h.color}`, opacity: pale?.has(h.id) ? 0.45 : 1 } : { background: h.color, opacity: (h.kind !== 'highlight' ? 0.2 : selected ? 0.25 : theme.blend === 'screen' ? 0.35 : 0.45) * (pale?.has(h.id) ? 0.45 : 1) }} />
      )))}
      {lifted.map((b, i) => (
        <div key={`l${i}`} data-lift draggable onDragStart={(e) => (e.shiftKey ? e.preventDefault() : onLift!(e))} title={tr`Arraste para o quadro`} className="absolute cursor-grab" style={placed(b as Box, scale)} />
      ))}
      {here.map((c) => c.id !== selected?.id && cover(passageOf(c), '', { borderBottom: `1.5px ${isDoubtful(c) ? 'dashed' : 'solid'} ${COLOURS.passage}99` }, `c${c.id}-`))}
      {noteHeld ? cover(cited, '', { background: COLOURS.passage, opacity: 0.32 }, 'p') : (!marked || resizing) && cover(passage, '', { background: hue, opacity: 0.32 }, 'p')}
      {note && cover(markerOf(note), 'outline-2', { background: COLOURS.marker, opacity: 0.55, outlineColor: COLOURS.marker }, 'm')}
      {noteHeld && resizing ? cover(resizing, '', { background: COLOURS.note, opacity: 0.28 }, 'n', note) : note?.parts.map((part, i) => cover(part, '', { background: COLOURS.note, opacity: 0.28 }, `n${i}-`))}
      {corrected?.flatMap((f) => (f.page_num === info.page_num ? f.boxes.map((b, i) => <div key={`w${f.id}-${i}`} data-corrected className="absolute pointer-events-none border-b-2 border-dotted border-[#2f9e5b]" style={placed(b, scale)} />) : []))}
      {cover(found, 'outline-2', { background: '#7fd1ff', opacity: 0.6, outlineColor: '#0b5fa5' }, 'f')}
      {cover(selection, '', { background: '#7c5cff', opacity: 0.35 }, 's')}
      {passage && !selection && <>{edge(0)}{edge(1)}</>}
      {frame ? <div className="absolute z-10 pointer-events-none border-2 border-dashed border-[#7c5cff] bg-[#7c5cff]/10" style={placed(frame, scale)} />
        : area ? area.page === info.page_num && <Edges box={area.box} scale={scale} outlined /> : showHighlights && !cropping && edges && <Edges box={edges} scale={scale} />}
      {comments && <Comments spots={spots} width={width} height={info.height * scale} room={room} scroller={scroller} on={comments} marked={marked} />}
    </div>
  );
}

const placed = ([x0, y0, x1, y1]: Box, scale: number) => ({ left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale });

/** The handles of a crop or of a figure, on its corners and on its sides. A figure has no highlight under it to show where it is. */
function Edges({ box, scale, outlined }: { box: Box; scale: number; outlined?: boolean }) {
  return (
    <div className={`absolute z-10 pointer-events-none${outlined ? ' border-2 border-dashed border-[#7c5cff]' : ''}`} style={placed(box, scale)}>
      {Object.entries(GRIPS).map(([name, { sides, cursor }]) => {
        const along = [0, 1].map((axis) => sides.find((s) => s % 2 === axis)).map((s) => (s === undefined ? '50%' : s < 2 ? '0%' : '100%'));
        return (
          <div key={name} data-grip={name} title={tr`Arraste para mudar as bordas`} className="absolute w-5 h-5 -ml-2.5 -mt-2.5 grid place-items-center pointer-events-auto touch-none" style={{ left: along[0], top: along[1], cursor }}>
            <span className="w-2.5 h-2.5 rounded-sm border border-white pointer-events-none" style={{ background: COLOURS.marker }} />
          </div>
        );
      })}
    </div>
  );
}

function Cover({ box: [x0, y0, x1, y1], scale, className, style, chosen, mark }: { box: number[]; scale: number; className: string; style: object; chosen?: boolean; mark?: number }) {
  return (
    <div data-chosen={chosen || undefined} data-mark={mark} className={`absolute pointer-events-none [mix-blend-mode:var(--blend)] ${className}`}
      style={{ left: x0 * scale - 1, top: y0 * scale, width: (x1 - x0) * scale + 2, height: (y1 - y0) * scale, ...style }} />
  );
}

/**
 * Where to scroll to: a page and an offset in its text or, for what is not text, a height in the page. In an EPUB, `down` is how far down the
 * screen the line of that offset goes, from 0 to 1, and without it the middle.
 */
export type Target = { place: [page: number, offset: number | null]; y?: number; down?: number };
