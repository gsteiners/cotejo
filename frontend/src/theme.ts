import { useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';
import { tr } from './lang';

/**
 * The colours of the program. Those of each theme are in `index.css`, and nowhere else: what is drawn asks for them by name, as
 * `var(--color-ink)`, and so changes with the theme by itself. `public/theme.js` puts the one that was kept before the page is drawn.
 * The paper of what is read is another choice, in the Reader (`reader/Appearance.tsx`).
 */
export const PROGRAM_THEMES = { azul: tr`Azul`, branco: tr`Branco`, monokai: 'Monokai', darcula: 'Darcula', gruvbox: 'Gruvbox' };
export type ProgramTheme = keyof typeof PROGRAM_THEMES;

const KEPT = 'cotejo.tema';
const root = document.documentElement;
const listeners = new Set<() => void>();
const now = (): ProgramTheme => (Object.hasOwn(PROGRAM_THEMES, root.dataset.theme ?? '') ? (root.dataset.theme as ProgramTheme) : 'azul');

function show(theme: string) {
  root.dataset.theme = theme;
  listeners.forEach((f) => f());
}
export function keepTheme(theme: ProgramTheme) {
  localStorage.setItem(KEPT, theme);
  show(theme);
}
addEventListener('storage', (e) => { if (e.key === KEPT && e.newValue) show(e.newValue); }); // the other windows

export const useTheme = () => useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f); }; }, now);
export const isLight = (theme: ProgramTheme) => theme === 'branco';

/** For what needs the colour itself, and not its name: a scale, or a drawing that leaves the page. */
export const valueOf = (name: string) => getComputedStyle(root).getPropertyValue(name).trim();

/** Does something with the screen in the colours of another theme, and brings back those it had before anybody sees it. */
export function inTheme<T>(theme: ProgramTheme, work: () => T): T {
  const before = now();
  if (theme === before) return work();
  flushSync(() => show(theme));
  try {
    return work();
  } finally {
    flushSync(() => show(before));
  }
}
