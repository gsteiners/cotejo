import { href } from '../route';

/**
 * The address of a highlight for what is kept outside the program, as a card in a drawing: it goes by the keys of Zotero, as our
 * ids change when a work is imported again. The page is for when the highlight is gone.
 *
 * That of a citation has its name (`citation_links.py`) in the place of the highlight, which is empty.
 */
export interface MarkLink { highlight: string; citation?: string; file: string; page: number }
const asked = (l: MarkLink): Record<string, string> => (l.citation ? { citacao: l.citation } : { destaque: l.highlight });

export const markLink = (l: MarkLink) => `${location.origin}/${href('leitor', null, { ...asked(l), arquivo: l.file, p: l.page || null })}`;

/** Where the reader for Android is published, and the same highlight or citation there: `src/links.ts` of `cotejo-android`. What comes after the `#` is not sent to the site. */
const ON_DEVICE = 'https://gsteiners.github.io/cotejo-android/';
export const deviceLink = (l: MarkLink) => `${ON_DEVICE}#${new URLSearchParams({ ...asked(l), arquivo: l.file, ...(l.page ? { p: String(l.page) } : {}) })}`;

/** When an address of another program was last opened: the browser asks then whether the page may be left, though it stays. */
export const outward = { at: 0 };
addEventListener('click', (e) => { const a = (e.target as Element).closest?.<HTMLAnchorElement>('a[href]'); if (a && !/^https?:$/.test(a.protocol)) outward.at = Date.now(); }, true);

/** What the address asks for; `here`, not to be given to another Reader. */
export function linkIn(params: URLSearchParams): (MarkLink & { here: boolean }) | null {
  const [highlight, citation] = [params.get('destaque') ?? '', params.get('citacao') ?? ''];
  return highlight || citation ? { highlight, ...(citation ? { citation } : {}), file: params.get('arquivo') ?? '', page: Number(params.get('p')) || 0, here: params.has('aqui') } : null;
}
