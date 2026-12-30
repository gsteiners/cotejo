import { useSyncExternalStore } from 'react';
import type { Area, href as Href } from '../route';

/**
 * The address of a map taken away as a page. It is kept here, and not in that of the browser: in a slide the page is inside another, whose
 * back button must go on being of the presentation, and a page that Quarto puts inside its own has no address to change.
 */
export type { Area };
export const LINKS: boolean = false;

let map = '';
/** The choices, step by step. */
let steps: string[] = [''];
const watching = new Set<() => void>();
const subscribe = (fn: () => void) => { watching.add(fn); return () => { watching.delete(fn); }; };
const now = () => steps[steps.length - 1];

export function beginAt(name: string, params: string) {
  map = name;
  steps = [params];
}

type To = Parameters<typeof Href>;
const written = (params: To[2] = {}) => new URLSearchParams(Object.entries(params).flatMap(([k, v]) => (v != null && v !== '' ? [[k, String(v)]] : []))).toString();
function move(next: string[]) {
  steps = next;
  watching.forEach((fn) => fn());
}
/** What would open another screen does nothing. */
export const go = (area: Area, id?: To[1], params?: To[2]) => { if (area === 'mapas' && id === map && written(params) !== now()) move([...steps, written(params)]); };
export const goInPlace = (area: Area, id?: To[1], params?: To[2]) => { if (area === 'mapas' && id === map) move([...steps.slice(0, -1), written(params)]); };

/** No link has where to go. An `<a>` without an address is only text. */
export const href = (() => undefined) as unknown as typeof Href;

export function useRoute() {
  const params = useSyncExternalStore(subscribe, now);
  return { area: 'mapas' as Area, id: map, params: new URLSearchParams(params) };
}
/** Goes back one step, when there is one. */
export const useBack = () => (useSyncExternalStore(subscribe, () => steps.length) > 1 ? () => move(steps.slice(0, -1)) : null);
