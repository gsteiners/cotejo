import { api } from '../api';
import { tr } from '../lang';
import { Card, CardWork, PIXELS, Picture, byWork, draw } from './draw';

/** As many as the server takes at a time. */
export const MOST = 300;
export const EMBEDDED = tr`Quando as anotações do PDF forem importadas no Zotero, os links passam a abrir só a página.`;

export const allOf = (works: CardWork[]) => works.flatMap((w) => w.items);
export const urlOf = (blob: Blob) => new Promise<string>((done, fail) => {
  const reader = new FileReader();
  reader.onload = () => done(reader.result as string);
  reader.onerror = () => fail(reader.error);
  reader.readAsDataURL(blob);
});
/** The picture of a crop, or null when its file is not there. */
async function pictureOf(c: Card): Promise<Picture | null> {
  const answer = await fetch(api.cropImage(c.id, c.area!, PIXELS));
  if (!answer.ok) return null;
  const blob = await answer.blob();
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-1', await blob.arrayBuffer()));
  const { width, height } = await createImageBitmap(blob);
  return { id: Array.from(digest, (n) => n.toString(16).padStart(2, '0')).join(''), dataURL: await urlOf(blob), width, height };
}

/** Draws the cards with the pictures of the crops, and says how many went without theirs. */
export async function gather(works: CardWork[], groups = byWork(works)) {
  const titles = new Map<Card, string>(works.flatMap((w) => w.items.map((c) => [c, w.title] as const)));
  const crops = allOf(works).filter((c) => c.area);
  const pictures = new Map<number, Picture>();
  await Promise.all(crops.map(async (c) => { const p = await pictureOf(c); if (p) pictures.set(c.id, p); }));
  const left = crops.length - pictures.size;
  const without = left > 0 && (left === 1 ? tr`Um recorte foi sem a imagem, porque o arquivo dele não está no caminho indicado.` : tr`${left} recortes foram sem a imagem, porque o arquivo deles não está no caminho indicado.`);
  return { drawn: draw(groups, (c) => titles.get(c)!, pictures), without };
}
