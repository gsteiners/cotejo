import type { MouseEvent } from 'react';
import { type Area, href, useRoute } from './route';
import { order, otherReader } from './sync';

/** The areas that can be in a window of their own, beside the Reader. Its address has `janela=1`, which `href` keeps from one screen of the area to another. */
const ALONE = ['codigos', 'mapas', 'dissertacao'] as const satisfies Area[];
export type Alone = (typeof ALONE)[number];

const nameOf = (area: Alone) => `cotejo-${area}`;
const sizeKey = (area: Alone) => `cotejo.${area}.janela`;
type Size = { width: number; height: number; left: number; top: number };

/** The area this window has alone, or null in one that has the whole program. */
export function useWindowed(): Alone | null {
  const { area, params } = useRoute();
  return params.get('janela') === '1' ? ALONE.find((a) => a === area) ?? null : null;
}

/** How it was when it was last closed or, the first time, beside this one, or over its right side when there is no room. The codes are narrow; the others need room for a panel. */
function lastSize(area: Alone): Size {
  try {
    const last = JSON.parse(localStorage.getItem(sizeKey(area)) ?? 'null');
    if (last?.width && last?.height) return last;
  } catch { /* the usual one */ }
  const { availLeft = 0, availTop = 0, availWidth, availHeight } = screen as Screen & { availLeft?: number; availTop?: number };
  const width = area === 'codigos' ? 440 : Math.min(1400, availWidth);
  return { width, height: availHeight, left: Math.min(screenX + outerWidth, availLeft + availWidth - width), top: availTop };
}
export const keepSize = (area: Alone) => {
  if (window.name === nameOf(area)) localStorage.setItem(sizeKey(area), JSON.stringify({ width: outerWidth, height: outerHeight, left: screenX, top: screenY }));
};

/** Opens an area in a window of its own, or brings it forward as it is; with `at`, it shows that screen. */
export function openWindow(area: Alone, at?: { id?: string; params: URLSearchParams }) {
  // This one has a name so that the other window can bring it forward, and open things in it.
  window.name ||= `cotejo-${Math.random().toString(36).slice(2)}`;
  const size = lastSize(area);
  // With no address, one that is already open stays where it was.
  const w = window.open('', nameOf(area), `popup,width=${size.width},height=${size.height},left=${size.left},top=${size.top}`);
  if (!w) return;
  const isNew = !w.location.hash.includes('janela=1');
  if (isNew || at) w.location.replace(new URL(href(area, at?.id, { ...Object.fromEntries(at?.params ?? []), janela: 1 }), location.href));
  // The size asked for above is that of the page, and changes with its zoom; this one is that of the window.
  if (isNew) w.resizeTo(size.width, size.height);
  w.focus();
}

/** A window, while it is open and still has the program: of one that went to another site nothing can be asked. */
function ours(w: Window | null): Window | null {
  try {
    return w && !w.closed && w.location.origin === location.origin ? w : null;
  } catch {
    return null;
  }
}
/** The tab with the whole program that this window opened, when the one it came from was gone. */
let opened: Window | null = null;
/** A browser only lets a window come forward for the one that opened it, or when it is opened again by its name. */
function bringForward(name: string) {
  if (name && [opened, opener].some((w) => ours(w)?.name === name)) window.open('', name);
}

/** Opens in the window this one was opened from, which has the whole program, or in a tab if it is gone. */
export function openInMain(to: string) {
  const from = ours(opener);
  if (from) from.name ||= 'cotejo-principal'; // a browser may forget the name of one that went to another site and came back
  opened = window.open(to, from?.name ?? 'cotejo-principal');
}

const areaOf = (hash: string) => hash.split(/[/?]/)[1];
/** In a window with one area, what is of another opens outside it: a passage in the Reader that is open, and the rest in the window this one came from. */
export async function openOutside(e: MouseEvent) {
  const link = (e.target as Element).closest<HTMLAnchorElement>('a[href^="#/"]');
  const to = link?.getAttribute('href') ?? '';
  if (!link || link.target || areaOf(to) === areaOf(location.hash) || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  const reader = to.startsWith('#/leitor/') ? otherReader() : null;
  if (reader && (await order(reader.id, { do: 'open', to })) !== null) return bringForward(reader.name);
  openInMain(to);
}
