import { useEffect, useRef, useSyncExternalStore } from 'react';
import type { Target } from './reader/PdfPages';

/**
 * The steps of this tab: each entry of the history of the browser, and where the page was when it was left. Going back, by the button of
 * the Reader, by Alt+← or by the browser, is always one sequence, as a jump inside a book is an entry too, with the same address.
 *
 * An entry has its number in `history.state`. The places are kept apart (`sessionStorage`), as they can only be written once the entry has
 * been left: by then the browser is already in the next one.
 */
export interface Left { work: number; document: number; target: Target; /** The page, or the chapter, to be read by the user. */ label: string }
interface Step { hash: string; left?: Left }

const KEPT = 'cotejo.passos';
const read = (): (Step | null)[] => {
  try {
    return JSON.parse(sessionStorage.getItem(KEPT) ?? '[]');
  } catch {
    return [];
  }
};
const numbered = (): number | undefined => history.state?.step;

const steps = read();
/** The number of this step. One that begins with the page has a hole before it: what is there may be another site. */
let now = numbered() ?? steps.length + 1;
/** Where the step the user came back to had been left, until the Reader goes there. */
let coming = steps[now]?.left ?? null;
/** How many times the user went back or forward. */
let turn = 0;
let where: (() => Left | null) | null = null;
let replacing = false;
const watching = new Set<() => void>();

function stamp() {
  if (numbered() !== now) history.replaceState({ ...history.state, step: now }, '');
  steps[now] = { ...steps[now], hash: location.hash };
}
function leave() {
  const left = where?.(); // nothing while a page is on its way, and then what was known stays
  if (left) steps[now] = { hash: location.hash, ...steps[now], left };
}
const keep = () => sessionStorage.setItem(KEPT, JSON.stringify(steps));
function begin() {
  now++;
  steps.length = now;
  coming = null;
}

/** To be called when the address may have changed. It may be called again for the same change. */
function settle() {
  const step = numbered();
  const same = location.hash === steps[now]?.hash;
  if (step === now) return stamp();
  // The browser puts a new entry over this one, and not after it, when its address is the same.
  if (step === undefined && (replacing || same)) { coming = null; return stamp(); }
  leave();
  if (step === undefined) {
    begin();
    stamp();
  } else {
    now = step;
    coming = steps[now]?.left ?? null;
    turn++;
    if (same) watching.forEach((fn) => fn()); // with another address, `useRoute` tells it
  }
  keep();
}
stamp();
addEventListener('popstate', settle);
addEventListener('hashchange', settle);
addEventListener('pagehide', () => { leave(); keep(); });

/** Goes to an address: another step or, in place, the same one. */
export function move(hash: string, inPlace = false) {
  replacing = inPlace;
  if (inPlace) location.replace(hash);
  else location.hash = hash;
  settle();
  replacing = false;
}

/** To be called before a jump that does not change the address, so that the place it begins at can be gone back to. */
export function takeStep() {
  leave();
  const [last, here] = [steps[now - 1], steps[now]];
  // The jump before this one moved nothing.
  if (here?.left && last?.hash === here.hash && JSON.stringify(last.left) === JSON.stringify(here.left)) return;
  begin();
  history.pushState({ step: now }, '');
  stamp();
  keep();
}

/** Changes when the user goes back or forward. */
export const useTurn = () => useSyncExternalStore((fn) => { watching.add(fn); return () => { watching.delete(fn); }; }, () => turn);

/** Where this step had been left in a work, when the user has just come back to it. It is told once. */
export function comeBack(work: number) {
  const left = coming?.work === work ? coming : null;
  if (left) coming = null;
  return left;
}

/** Says, when asked, where the Reader is now. */
export function useWhere(tell: () => Left | null) {
  const latest = useRef(tell);
  latest.current = tell;
  useEffect(() => {
    const mine = () => latest.current();
    where = mine;
    return () => { if (where === mine) where = null; };
  }, []);
}

export const stepNow = () => now;
/** The steps before and after this one, when they are known. */
export const around = () => ({ back: steps[now - 1] ?? null, ahead: steps[now + 1] ?? null });
