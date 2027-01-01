import { urlOf } from '../cards/gather';
import { LANG, tr } from '../lang';
import type { ProgramTheme } from '../theme';
import type { Kept } from './kept';

const escaped = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');

/** The page: that of `vite.saved.config.ts`, with what was kept inside. `size` is that of its window (`stage.ts`), or empty. */
export async function write(kept: Kept, theme: ProgramTheme, size: string): Promise<Blob> {
  const answer = await fetch('/saved.html');
  const page = await answer.text();
  // Without it, the server gives the page of the program.
  if (!answer.ok || !page.includes('{{kept}}')) throw new Error(tr`A interface está incompleta: rode “bun run build” na pasta frontend.`);
  const packed = await new Response(new Blob([JSON.stringify(kept)]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
  const values = { language: LANG, theme, size, title: escaped(`${kept.title} · Cotejo`), kept: (await urlOf(packed)).split(',')[1] };
  // The first of each, which is before the code: whatever is like them in it stays.
  return new Blob([Object.entries(values).reduce((all, [name, value]) => all.replace(`{{${name}}}`, () => value), page)], { type: 'text/html;charset=utf-8' });
}
