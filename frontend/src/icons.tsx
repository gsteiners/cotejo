import { ButtonHTMLAttributes, ReactNode, useEffect, useRef } from 'react';
import { tr } from './lang';

/**
 * The pictures of the buttons. The same use has the same picture everywhere, also in the reader of the tablet (`Selection.tsx` there), from
 * which come those of citing, translating and closing. A new one is drawn as these, in lines over 24 points, and goes in the legend of `HelpDialog`.
 *
 * Only a tool that comes back in many screens is a picture. The main task of a screen, a state, and what is seldom done or cannot be undone
 * stay in words, as nobody would guess them.
 */
const PICTURES = {
  code: <><path d="M3 4v7l9.4 9.4a1.6 1.6 0 0 0 2.2 0l5.8-5.8a1.6 1.6 0 0 0 0-2.2L11 3H4a1 1 0 0 0-1 1z" /><path d="M7.5 7.5h.01" strokeWidth="3" /></>,
  comment: <path d="M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-8.5L7 20.5V16H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z" />,
  cite: <><path d="M9.5 5C6.5 6 4 8.5 4 12.5V17h5.5v-5.5H6.7M18.5 5c-3 1-5.5 3.5-5.5 7.5" /><path d="M18 12.5v8M14 16.5h8" /></>,
  note: <><path d="M5 3h14a1 1 0 0 1 1 1v10.5L13.5 21H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" /><path d="M20 14.5h-6.5V21M8 8h8M8 12h4" /></>,
  star: <path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z" />,
  keep: <path d="M4.5 12.5l5 5 10-11" />,
  translate: <><path d="M2.5 5.5h11M8 3v2.5M11 5.5c-.8 3.5-4 7-8 8.5M5 8.5c1.2 2.5 3.5 4.5 6 5.5" /><path d="M12 21l4.5-10L21 21M13.6 17.5h5.8" /></>,
  panel: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M14.5 4v16" /></>,
  card: <><rect x="8" y="8" width="13" height="13" rx="1.5" /><path d="M16 4.5V4a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h.5" /></>,
  board: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 8.5h5v3.5H7zM13 14h4v2.5h-4zM12 10h3v4" /></>,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  contents: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9.5 4v16" /></>,
  pages: <path d="M4 3h6.5v8H4zM13.5 3H20v8h-6.5zM4 14h6.5v7H4zM13.5 14H20v7h-6.5z" />,
  beside: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M12 4v16" /></>,
  fit: <path d="M3 4v16M21 4v16M7 12h10M10 8.5L6.5 12l3.5 3.5M14 8.5l3.5 3.5-3.5 3.5" />,
  comments: <><path d="M3 3.5h12.5v8.5H8.5L5 15v-3H3z" /><path d="M19 8.5h2V17h-2v3l-3.5-3H9.5" /></>,
  crop: <path d="M6.5 2v15.5H22M2 6.5h15.5V22" />,
  figure: <><rect x="3" y="4" width="18" height="16" rx="2" /><circle cx="8.5" cy="9.5" r="1.6" /><path d="M3.5 18l5-4.5 3 2.5 4.5-5 5 5" /></>,
  undo: <path d="M8.5 4.5L4 9l4.5 4.5M4 9h10.5a5.5 5.5 0 0 1 0 11H10" />,
  redo: <path d="M15.5 4.5L20 9l-4.5 4.5M20 9H9.5a5.5 5.5 0 0 0 0 11H14" />,
  back: <path d="M20 12H4.5M11 5.5L4.5 12l6.5 6.5" />,
  ahead: <path d="M4 12h15.5M13 5.5l6.5 6.5-6.5 6.5" />,
  up: <path d="M12 20V4.5M5.5 11L12 4.5l6.5 6.5" />,
  down: <path d="M12 4v15.5M5.5 13l6.5 6.5 6.5-6.5" />,
  codesWindow: <><path d="M3 9.5v5l6 6a1.5 1.5 0 0 0 2.1 0l4.1-4.1a1.5 1.5 0 0 0 0-2.1L9.4 8.5H4a1 1 0 0 0-1 1z" /><path d="M6.8 12.3h.01" strokeWidth="2.6" /><path d="M15 9l6-6M16 3h5v5" /></>,
  window: <path d="M12 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M13 11l8-8M15.5 3H21v5.5" />,
  underline: <path d="M6.5 3.5V10a5.5 5.5 0 0 0 11 0V3.5M5 20.5h14" />,
  marker: <path d="M14.5 3.5l6 6-9 9H8l-2.5-2.5v-3.5zM5.5 16L3 20.5h6" />,
  reference: <><path d="M9 4H6a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V5a1 1 0 0 0-1-1h-3M9 2.5h6v3.5H9z" /><path d="M11 10.5c-1.5.6-2.3 1.7-2.3 3.5v1.5H11M15.8 10.5c-1.5.6-2.3 1.7-2.3 3.5v1.5h2.3" /></>,
  link: <path d="M10 14a4 4 0 0 0 5.9.4l3.2-3.2a4 4 0 0 0-5.7-5.7L12 6.9M14 10a4 4 0 0 0-5.9-.4l-3.2 3.2a4 4 0 0 0 5.7 5.7l1.4-1.4" />,
  join: <path d="M5 3.5c0 6.5 7 5 7 11V20M19 3.5c0 6.5-7 5-7 11M8.5 17l3.5 3.5 3.5-3.5" />,
  split: <path d="M12 21v-6.5C12 9 5 10.5 5 4.5M12 14.5C12 9 19 10.5 19 4.5M2 7l3-3.5L8 7M16 7l3-3.5L22 7" />,
  show: <><circle cx="12" cy="12" r="6" /><path d="M12 2v5M12 17v5M2 12h5M17 12h5" /></>,
  zotero: <path d="M5.5 4.5h13L5.5 19.5h13" strokeWidth="2.5" />,
  obsidian: <path d="M12.5 2.5L6 8l-1.5 8.5 6.5 5 7-3L19.5 11zM12.5 2.5L10 12l1 9.5M10 12l8 6.5" />,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5.5M14 11v5.5" />,
  pencil: <path d="M4 20l1-4.5L16 4.5 19.5 8 8.5 19zM13.5 7l3.5 3.5" />,
  later: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5.5l3.5 2" /></>,
  list: <><path d="M9 6h11M9 12h11M9 18h11" /><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01" strokeWidth="3" /></>,
  quotes: <path d="M10 5.5C6.5 6.5 4.5 9 4.5 13v5H10v-5.5H7M19.5 5.5C16 6.5 14 9 14 13v5h5.5v-5.5h-3" />,
  spark: <path d="M11 3.5l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 16v5M16.5 18.5h5" />,
  bare: <><path d="M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" /><path d="M9.3 9.5a2.7 2.7 0 1 1 4 2.4c-.9.5-1.3 1-1.3 1.9" /><path d="M12 17h.01" strokeWidth="2.6" /></>,
  map: <><circle cx="6" cy="7" r="2.5" /><circle cx="18" cy="5.5" r="2.5" /><circle cx="14" cy="18" r="3" /><path d="M8.5 6.7l7-.9M7.3 9.2l4.9 6.4M17.3 8l-2.5 7" /></>,
  book: <path d="M12 6c-2-1.5-5-2-9-2v14c4 0 7 .5 9 2 2-1.5 5-2 9-2V4c-4 0-7 .5-9 2zM12 6v14" />,
  settings: <><path d="M3.5 7h8M17.5 7h3M3.5 17h3M12.5 17h8" /><circle cx="14.5" cy="7" r="2.7" /><circle cx="9.5" cy="17" r="2.7" /></>,
  power: <path d="M12 3v8.5M7 6.2a8 8 0 1 0 10 0" />,
  bring: <path d="M12 3v11.5M7 10l5 5 5-5M4 15.5V19a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3.5" />,
  all: <path d="M2.5 12.5l4.5 4.5 9-10M12 16l1.5 1.5L22 8" />,
  done: <><circle cx="12" cy="12" r="8.5" /><path d="M8 12.5l2.8 2.8L16 9.5" /></>,
  save: <path d="M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8 4v4.5h7V4M8 20v-6.5h8V20" />,
  goal: <path d="M5 21V4h13l-3 4.5 3 4.5H5" />,
  again: <path d="M4 11a8 8 0 0 1 14.3-4L20 9M20 4v5h-5M20 13a8 8 0 0 1-14.3 4L4 15M4 20v-5h5" />,
} satisfies Record<string, ReactNode>;
export type PictureName = keyof typeof PICTURES;

export const Picture = ({ name, className = 'w-4 h-4', full }: { name: PictureName; className?: string; /** Painted inside, for what is on. */ full?: boolean }) => (
  <svg className={`shrink-0 ${className}`} viewBox="0 0 24 24" fill={full ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{PICTURES[name]}</svg>
);

/** What a picture needs to be understood: its name for who does not see it, and for `Tips`, which shows it with the rest of what there is to say. */
export const named = (name: string, hint?: string) => ({ 'aria-label': name, 'aria-description': hint, 'data-tip': name });

interface Pictured { picture: PictureName; name: string; /** What it does, when the name does not say it all, and its key. */ hint?: string; full?: boolean }

/** A button that is a picture. What goes inside, as a number, is shown beside it. */
export const IconButton = ({ picture, name, hint, full, pressed, className = '', children, ...button }: Pictured & { pressed?: boolean } & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'name'>) => (
  <button type="button" className={`btn btn-icon ${className}`} aria-pressed={pressed} {...button} {...named(name, hint)}><Picture name={picture} full={full} />{children}</button>
);

export const IconLink = ({ picture, name, hint, href }: Pictured & { href: string }) => (
  <a className="btn btn-icon" href={href} {...named(name, hint)}><Picture name={picture} /></a>
);

export const CloseButton = ({ name = tr`Fechar`, hint, className, onClick }: { name?: string; hint?: string; className?: string; onClick: () => void }) => (
  <IconButton picture="close" name={name} hint={hint} className={className} onClick={onClick} />
);

const OPENS = 350;
/** Going from one button to the next, the others say their names at once. */
const FOLLOWS = 600;
const GAP = 6;

/**
 * The name of the button under the mouse, or of the one reached with Tab: sooner than the browser would say it, and also for who does not use
 * the mouse. One for the whole program, over whatever is open (`popover`), as what scrolls would cut one inside it. It repeats what `named`
 * already says to a screen reader, so it is hidden from it.
 */
export function Tips() {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current!;
    let timer = 0, closed = 0, tabbed = false;
    let on: HTMLElement | null = null;
    const close = () => {
      clearTimeout(timer);
      if (el.matches(':popover-open')) { el.hidePopover(); closed = Date.now(); }
      on = null;
    };
    const open = () => {
      if (!on?.isConnected) return close();
      const [name, hint] = el.children as unknown as HTMLElement[];
      name.textContent = on.dataset.tip!;
      hint.textContent = on.getAttribute('aria-description') ?? '';
      hint.hidden = !hint.textContent;
      el.showPopover();
      const at = on.getBoundingClientRect();
      const under = at.bottom + GAP;
      el.style.top = `${under + el.offsetHeight + GAP <= innerHeight ? under : at.top - GAP - el.offsetHeight}px`;
      el.style.left = `${Math.max(GAP, Math.min(at.left + at.width / 2 - el.offsetWidth / 2, innerWidth - el.offsetWidth - GAP))}px`;
    };
    const over = (e: Event) => {
      const to = (e.target as Element).closest?.<HTMLElement>('[data-tip]') ?? null;
      if (to === on) return;
      close();
      on = to;
      if (to) timer = window.setTimeout(open, Date.now() - closed < FOLLOWS ? 0 : OPENS);
    };
    // Only with Tab: a dialog gives the focus to its first button when it opens, and nobody asked for its name.
    const focused = (e: FocusEvent) => { if (tabbed) { close(); on = (e.target as Element).closest<HTMLElement>('[data-tip]'); if (on) open(); } };
    const key = (e: KeyboardEvent) => { tabbed = e.key === 'Tab'; close(); };
    const left = (e: MouseEvent) => { if (!e.relatedTarget) close(); };
    addEventListener('mouseover', over);
    addEventListener('mouseout', left);
    addEventListener('focusin', focused);
    addEventListener('keydown', key, true);
    addEventListener('pointerdown', close, true);
    addEventListener('scroll', close, true);
    return () => {
      close();
      removeEventListener('mouseover', over);
      removeEventListener('mouseout', left);
      removeEventListener('focusin', focused);
      removeEventListener('keydown', key, true);
      removeEventListener('pointerdown', close, true);
      removeEventListener('scroll', close, true);
    };
  }, []);
  return (
    <div ref={box} popover="manual" aria-hidden className="card fixed inset-auto m-0 px-2.5 py-1.5 max-w-72 text-xs text-inherit shadow-lg pointer-events-none">
      <p className="font-medium" /><p className="text-muted mt-0.5" />
    </div>
  );
}
