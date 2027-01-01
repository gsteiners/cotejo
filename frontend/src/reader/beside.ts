import { RefObject, useEffect, useLayoutEffect, useRef } from 'react';

const GAP = 8;

/** Where the selection is on the screen, from what the views mark with `data-chosen`; null while none of it is drawn. */
function whereChosen(root: HTMLElement) {
  const boxes = [...root.querySelectorAll('[data-chosen]')].flatMap((e) => [...e.getClientRects()]);
  if (!boxes.length) return null;
  const last = boxes[boxes.length - 1];
  return { left: boxes.length > 1 && boxes[0].top < last.top - 4 ? Math.min(...boxes.map((b) => b.left)) : boxes[0].left, top: Math.min(...boxes.map((b) => b.top)), bottom: Math.max(...boxes.map((b) => b.bottom)) };
}

/**
 * Keeps a box next to what is selected as the text scrolls: under it, or over it where there is no room. `view` is what holds the document. Esc closes the box,
 * and not the selection.
 */
export function useBeside(view: RefObject<HTMLElement | null>, onClose: () => void) {
  const box = useRef<HTMLDivElement>(null);
  const place = () => {
    const el = box.current;
    const root = view.current;
    if (!el || !root) return;
    const at = whereChosen(root);
    const around = root.getBoundingClientRect();
    const height = el.offsetHeight;
    // Under the selection; over it where there is no room; and at the foot of the document when the selection takes it all or left the screen.
    const foot = Math.min(around.bottom, innerHeight) - height - GAP;
    const top = !at || at.bottom < around.top || at.top > around.bottom ? foot
      : at.bottom + GAP <= foot ? at.bottom + GAP
      : at.top - GAP - height >= around.top ? at.top - GAP - height : foot;
    el.style.top = `${Math.max(GAP, top)}px`;
    el.style.left = `${Math.max(GAP, Math.min(at?.left ?? around.left + GAP, innerWidth - el.offsetWidth - GAP))}px`;
  };
  useLayoutEffect(place);
  useEffect(() => {
    let frame = 0;
    const again = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(place); };
    // Before the shortcuts of the Reader, where Esc lets go of the selection.
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape' && !(e.target as HTMLElement).closest('dialog')) { e.stopImmediatePropagation(); onClose(); } };
    addEventListener('scroll', again, true);
    addEventListener('resize', again);
    addEventListener('keydown', escape, true);
    return () => { cancelAnimationFrame(frame); removeEventListener('scroll', again, true); removeEventListener('resize', again); removeEventListener('keydown', escape, true); };
  }, [onClose]);
  return box;
}
