/**
 * In the place of `localStorage`, which the demonstration would share with the reader of the tablet, as both are in one site: see `vite.demo.config.ts`. What the
 * interface keeps goes to `sessionStorage`, under a name of our own. So it is of this tab, and goes away with it.
 */
const NAME = 'cotejo-demo.';
const own = window.sessionStorage;

(globalThis as unknown as { demoKept: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> }).demoKept = {
  getItem: (key) => own.getItem(NAME + key),
  setItem: (key, value) => own.setItem(NAME + key, value),
  removeItem: (key) => own.removeItem(NAME + key),
};
export const language = () => own.getItem(`${NAME}cotejo.idioma`);
export const keepLanguage = (to: string) => own.setItem(`${NAME}cotejo.idioma`, to);
export const theme = () => own.getItem(`${NAME}cotejo.tema`);
