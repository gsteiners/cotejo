import { CSSProperties, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../api';
import { CloseButton, named } from '../icons';
import { tr } from '../lang';
import type { Figure } from '../types';
import { useWheelZoom } from './zoom';

/** Some pictures have no background, and count on white paper. On a dark one they keep their colours, a little darker. */
const ON = { light: { mixBlendMode: 'multiply' }, dark: { filter: 'brightness(0.88)' } } satisfies Record<string, CSSProperties>;
/** One in the middle of a line is as a letter, and is turned over as the pages of a PDF are. */
const TURNED: CSSProperties = { background: 'none', filter: 'invert(1) hue-rotate(180deg) brightness(0.88)', mixBlendMode: 'screen' };

/**
 * A picture of an EPUB in its place in the text. The box has its size before the picture comes, so nothing moves when it does: it grows with
 * the letters, but never past the lines, nor taller than what is seen of the text (`cqh`, as the view is a container). It is no text: it has no `data-o`, and is not selected.
 */
export function FigureBox({ doc, figure, light, onOpen }: { doc: number; figure: Figure; light: boolean; onOpen: () => void }) {
  const [failed, setFailed] = useState(false);
  const { width, height, inline, alt } = figure;
  const box: CSSProperties = { width: `min(100%, ${width / 16}em, calc(max(90cqh, 15em) * ${width / height}))`, aspectRatio: `${width} / ${height}` };
  const image = (
    <img src={api.figure(doc, figure.name)} alt={alt || (inline ? '' : tr`Figura`)} loading="lazy" decoding="async" draggable={false} onError={() => setFailed(true)}
      className="block w-full h-full object-contain bg-white" style={light ? ON.light : inline ? TURNED : ON.dark} />
  );
  if (inline) return <span className="inline-block align-text-bottom mx-[0.2em] select-none" style={box}>{!failed && image}</span>;
  if (failed) return <p data-block className="mx-auto mb-3 grid place-items-center text-center text-xs text-muted border border-line rounded p-2 select-none overflow-hidden" style={box}>{alt || tr`Não consegui mostrar esta figura.`}</p>;
  return <button type="button" data-block className="block mx-auto mb-3 select-none !cursor-zoom-in" style={box} onClick={onOpen} aria-description={tr`Ampliar a figura`}>{image}</button>;
}

const MOST = 8;
const EDGE = 16;

/** A picture alone on the screen: whole at first, and then as large as one makes it. */
export function Enlarged({ doc, figure, onClose }: { doc: number; figure: Figure; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [zoom, setZoom] = useState(1);
  useLayoutEffect(() => {
    dialog.current!.showModal();
    box.current!.focus();
    const observer = new ResizeObserver(() => setRoom({ width: box.current!.offsetWidth, height: box.current!.offsetHeight }));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const whole = Math.max(0, Math.min((room.width - 2 * EDGE) / figure.width, (room.height - 2 * EDGE) / figure.height));
  const [width, height] = [figure.width * whole * zoom, figure.height * whole * zoom];

  // What is under the mouse, or in the middle, stays there when the zoom changes.
  const held = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const image = useRef<HTMLImageElement>(null);
  const change = (factor: number, x = room.width / 2, y = room.height / 2) => {
    const [at, outer] = [image.current!.getBoundingClientRect(), box.current!.getBoundingClientRect()];
    held.current = { x: (outer.left + x - at.left) / at.width, y: (outer.top + y - at.top) / at.height, left: x, top: y };
    setZoom((z) => Math.min(MOST, Math.max(1, z * factor)));
  };
  useLayoutEffect(() => {
    const h = held.current;
    if (!h) return;
    const [at, outer] = [image.current!.getBoundingClientRect(), box.current!.getBoundingClientRect()];
    box.current!.scrollLeft += at.left + h.x * at.width - outer.left - h.left;
    box.current!.scrollTop += at.top + h.y * at.height - outer.top - h.top;
    held.current = null;
  }, [zoom]);
  useWheelZoom(box, change);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.altKey) return;
    if (e.key === '+' || e.key === '=') change(1.5);
    else if (e.key === '-') change(1 / 1.5);
    else if (e.key === '0') setZoom(1);
    else return;
    e.preventDefault(); // with Ctrl the browser would make the whole program larger
  };
  /** Dragging takes the picture along; a click outside it closes. */
  const drag = useRef<{ x: number; y: number } | null>(null);
  const move = (e: React.PointerEvent) => {
    if (!drag.current) return;
    box.current!.scrollLeft -= e.clientX - drag.current.x;
    box.current!.scrollTop -= e.clientY - drag.current.y;
    drag.current = { x: e.clientX, y: e.clientY };
  };
  return (
    <dialog ref={dialog} aria-label={figure.alt || tr`Figura`} onClose={onClose} onKeyDown={onKey} className="m-0 p-0 w-full h-dvh max-w-none max-h-none bg-page text-inherit">
      <div className="h-full flex flex-col">
        <header className="flex items-center gap-2 px-3 py-2 border-b border-line bg-card">
          <p className="flex-1 min-w-0 truncate text-sm text-muted" title={figure.alt}>{figure.alt}</p>
          <span className="inline-flex">
            <button className="btn rounded-r-none" disabled={zoom <= 1} onClick={() => change(1 / 1.5)} {...named(tr`Diminuir a figura (−, ou Ctrl e a roda do mouse)`)}>−</button>
            <button className="btn rounded-none border-x-0" disabled={zoom === 1} onClick={() => setZoom(1)} data-tip={tr`Mostrar a figura toda (0)`}>{tr`Inteira`}</button>
            <button className="btn rounded-l-none" disabled={zoom >= MOST} onClick={() => change(1.5)} {...named(tr`Aumentar a figura (+, ou Ctrl e a roda do mouse)`)}>+</button>
          </span>
          <CloseButton name={tr`Fechar a figura`} hint="Esc" onClick={() => dialog.current!.close()} />
        </header>
        <div ref={box} tabIndex={0} aria-label={tr`Figura`} className="flex-1 min-h-0 overflow-auto outline-none grid" onClick={(e) => { if (e.target === box.current) dialog.current!.close(); }}>
          <img ref={image} src={api.figure(doc, figure.name)} alt={figure.alt || tr`Figura`} draggable={false} className={`m-auto max-w-none bg-white object-contain ${zoom > 1 ? 'cursor-grab active:cursor-grabbing' : ''}`} style={{ width, height }}
            onPointerDown={(e) => { if (e.button) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { x: e.clientX, y: e.clientY }; }} onPointerMove={move} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} />
        </div>
      </div>
    </dialog>
  );
}
