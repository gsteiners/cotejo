import { KeyboardEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { DocumentInfo, PageInfo, pageLabel } from '../types';
import { Look, THEMES } from './Appearance';
import { useDrawn } from './PdfPages';
import { Line, Turn } from './line';

const LEAST = 88; // the narrowest a page gets before there is one less in each row
const GAP = 10;
const LABEL = 20;
const TALLEST = 2; // times its width: a taller page is made smaller, to fit
/** Of the images, always the same, so that a change in the width of the panel draws none again: enough for the widest page on a sharp screen. */
const PIXELS = 280;
/** Apart from that of the pages, which would make these wait: each takes some hundredths of a second, even in a heavy scan. */
const line = new Line();

const heightOf = (p: PageInfo) => Math.min(TALLEST, p.height / p.width);

/**
 * The pages of a PDF in small, to find one by how it looks and go to it. Only those near what is on the screen exist, as in `PdfPages`. It follows
 * the page being read, but scrolling here moves nothing there.
 */
export function Thumbs({ doc, page, look, marks, onGo }: { doc: DocumentInfo; page: number; look: Look; /** The colours of the highlights of each page. */ marks: Map<number, string[]>; onGo: (page: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [top, setTop] = useState(0);
  useLayoutEffect(() => {
    const el = box.current!;
    const observer = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const across = Math.max(1, Math.floor((size.width - GAP) / (LEAST + GAP)));
  const wide = Math.max(1, (size.width - GAP) / across - GAP);
  /** Where each row starts, and where the last one ends. */
  const starts = useMemo(() => {
    const all = [GAP];
    for (let i = 0; i < doc.pages.length; i += across) all.push(all[all.length - 1] + Math.max(...doc.pages.slice(i, i + across).map(heightOf)) * wide + LABEL + GAP);
    return all;
  }, [doc, across, wide]);
  const rows = starts.length - 1;
  const rowAt = (y: number) => Math.max(0, Math.min(rows - 1, starts.findLastIndex((s) => s <= y)));
  const row = Math.floor((page - 1) / across);

  /** The first page on the screen, and whether the one being read is there: what stays when the width changes. */
  const seen = useRef({ first: 0, current: true });
  const scrolled = () => {
    const at = box.current!.scrollTop;
    seen.current = { first: rowAt(at) * across, current: starts[row + 1] > at && starts[row] < at + size.height };
    setTop(at);
  };
  const centre = () => { box.current!.scrollTop = (starts[row] + starts[row + 1] - size.height) / 2; };
  useLayoutEffect(() => {
    if (!size.width) return;
    if (seen.current.current) centre();
    else box.current!.scrollTop = starts[Math.floor(seen.current.first / across)] - GAP;
    scrolled();
  }, [starts, !size.width]);
  useLayoutEffect(() => {
    if (!size.width) return;
    const at = box.current!.scrollTop;
    if (starts[row + 1] < at - size.height || starts[row] > at + 2 * size.height) centre(); // it went far
    else if (starts[row] - GAP < at) box.current!.scrollTop = starts[row] - GAP;
    else if (starts[row + 1] > at + size.height) box.current!.scrollTop = starts[row + 1] - size.height;
    scrolled();
  }, [page]);

  /** Where the last key went: the next one may come before the page follows. */
  const asked = useRef({ page: 0, until: 0 });
  const key = (e: KeyboardEvent) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const from = performance.now() < asked.current.until ? asked.current.page : page;
    const to = { ArrowLeft: from - 1, ArrowRight: from + 1, ArrowUp: from - across, ArrowDown: from + across, Home: 1, End: doc.pages.length }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    if (!doc.pages[to - 1] || to === from) return;
    asked.current = { page: to, until: performance.now() + 300 };
    onGo(to);
  };

  const first = rowAt(top - size.height / 2) * across;
  const last = (rowAt(top + 1.5 * size.height) + 1) * across;
  const upper = rowAt(top) * across;
  return (
    <div ref={box} id="miniaturas" className="h-full overflow-y-auto [scrollbar-gutter:stable] focus-visible:outline-2 focus-visible:outline-accent focus-visible:-outline-offset-2" tabIndex={0} role="listbox" aria-label={tr`Páginas`} aria-activedescendant={`miniatura-${page}`} onScroll={scrolled} onKeyDown={key}>
      <div role="presentation" className="relative" style={{ height: starts[rows] }}>
        {size.width > 0 && doc.pages.slice(first, last).map((p, i) => {
          const at = first + i;
          const its = Math.floor(at / across);
          return (
            <Thumb key={p.page_num} doc={doc.id} info={p} look={look} colors={marks.get(p.page_num)} current={p.page_num === page} left={GAP + (at % across) * (wide + GAP)} top={starts[its]} width={wide}
              turn={{ onScreen: starts[its + 1] > top && starts[its] < top + size.height, after: at - upper }} onClick={() => { asked.current.until = 0; box.current!.focus({ preventScroll: true }); onGo(p.page_num); }} />
          );
        })}
      </div>
    </div>
  );
}

function Thumb({ doc, info, look, colors, current, left, top, width, turn, onClick }: { doc: number; info: PageInfo; look: Look; colors?: string[]; current: boolean; left: number; top: number; width: number; turn: Turn; onClick: () => void }) {
  const [drawn, onDrawn] = useDrawn(api.pageImage(doc, info.page_num, PIXELS), turn, line);
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [drawn]);
  const theme = THEMES[look.theme];
  return (
    <div id={`miniatura-${info.page_num}`} role="option" aria-selected={current} className="group absolute cursor-pointer" style={{ left, top, width }} title={colors ? tr`${pageLabel(info)}, com destaques` : pageLabel(info)} onClick={onClick}>
      <div className={`shadow ${current ? 'outline-3 outline-accent' : 'group-hover:outline-2 outline-muted'}`} style={{ height: heightOf(info) * width, background: theme.paper }}>
        {drawn && !failed && <img src={drawn} alt="" draggable={false} className="w-full h-full object-contain" style={theme.image} onLoad={() => onDrawn(true)} onError={() => { setFailed(true); onDrawn(false); }} />}
      </div>
      <div className={`flex items-center justify-center gap-1 text-xs tabular-nums ${current ? 'text-strong font-semibold' : 'text-muted'}`} style={{ height: LABEL }}>
        <span className="truncate">{info.printed_page || info.page_num}</span>
        {colors?.slice(0, 4).map((c) => <span key={c} className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: c }} />)}
      </div>
    </div>
  );
}
