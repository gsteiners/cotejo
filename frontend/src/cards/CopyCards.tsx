import { useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { tr } from '../lang';
import { Dialog, ErrorNote, useAction } from '../ui';
import { Card, CardWork, PIXELS, Picture, byCode, byWork, draw } from './draw';

/** As many as the server takes at a time, and from how many on the drawing gets hard to use. */
const MOST = 300, MANY = 60;

const allOf = (works: CardWork[]) => works.flatMap((w) => w.items);
const urlOf = (blob: Blob) => new Promise<string>((done, fail) => {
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
/** Leaves the cards in the clipboard, and says how many crops went without their picture. */
const put = async (works: CardWork[], groups = byWork(works)) => {
  const titles = new Map<Card, string>(works.flatMap((w) => w.items.map((c) => [c, w.title] as const)));
  const crops = allOf(works).filter((c) => c.area);
  const pictures = new Map<number, Picture>();
  await Promise.all(crops.map(async (c) => { const p = await pictureOf(c); if (p) pictures.set(c.id, p); }));
  await navigator.clipboard.writeText(draw(groups, (c) => titles.get(c)!, pictures));
  const without = crops.length - pictures.size;
  return without > 0 && (without === 1 ? tr`Um recorte foi sem a imagem, porque o arquivo dele não está no caminho indicado.` : tr`${without} recortes foram sem a imagem, porque o arquivo deles não está no caminho indicado.`);
};
const EMBEDDED = tr`Quando as anotações do PDF forem importadas no Zotero, os links passam a abrir só a página.`;

/** Copies one highlight as a card, and gives what to say to the user. */
export async function copyCard(id: number): Promise<string> {
  const { works } = await api.cards([id]);
  const without = await put(works);
  return [tr`Cartão copiado. No Excalidraw, clique em um ponto vazio e use Ctrl+V.`, without, allOf(works)[0].embedded && EMBEDDED].filter(Boolean).join(' ');
}

/** Copies many, in columns by work or by code. */
export function CardsDialog({ ids, asked = [], onClose }: { ids: number[]; /** The codes the highlights were found by. */ asked?: string[]; onClose: () => void }) {
  const { codes } = useShared();
  const [by, setBy] = useState<'work' | 'code'>('work');
  const [done, setDone] = useState('');
  const { busy, error, run } = useAction();
  const copy = () => run(async () => {
    setDone('');
    const { works, left } = await api.cards(ids);
    const cards = allOf(works);
    const without = await put(works, by === 'work' ? byWork(works) : byCode(works, asked, codes?.codes.map((c) => c.key) ?? [], tr`Sem código`));
    setDone([
      cards.length === 1 ? tr`1 cartão copiado.` : tr`${cards.length} cartões copiados.`, tr`No Excalidraw, clique em um ponto vazio e use Ctrl+V.`,
      left > 0 && (left === 1 ? tr`Um destaque sem texto nem comentário ficou de fora.` : tr`${left} destaques sem texto nem comentário ficaram de fora.`), without, cards.some((c) => c.embedded) && EMBEDDED,
    ].filter(Boolean).join(' '));
  });
  return (
    <Dialog title={ids.length === 1 ? tr`Copiar 1 destaque como cartão` : tr`Copiar ${ids.length} destaques como cartões`} onClose={onClose}>
      {ids.length > MOST ? <p>{tr`São muitos para um desenho só. Escolha até ${MOST}, por uma obra ou um código, por exemplo.`}</p> : (
        <>
          <p>{tr`Para colar no Excalidraw. Em cada cartão, o trecho abre o destaque no Cotejo, e a referência o abre no Zotero.`}</p>
          <fieldset className="my-4 space-y-1.5">
            <legend className="label">{tr`Em colunas`}</legend>
            <label className="flex gap-2"><input data-first type="radio" name="cartoes" checked={by === 'work'} onChange={() => setBy('work')} />{tr`Por obra, na ordem da leitura`}</label>
            <label className="flex gap-2"><input type="radio" name="cartoes" checked={by === 'code'} onChange={() => setBy('code')} />{tr`Por código. Um destaque com vários aparece uma vez só, no primeiro deles`}</label>
          </fieldset>
          {ids.length > MANY && <p className="border border-line rounded px-3 py-2 my-3 text-xs">{tr`Com mais de ${MANY} cartões, o desenho pode ficar lento e difícil de ler.`}</p>}
          <ErrorNote>{error}</ErrorNote>
          <button className="btn btn-primary" disabled={busy} onClick={copy}>{busy ? tr`Copiando…` : tr`Copiar`}</button>
        </>
      )}
      <p role="status" className="mt-3">{done}</p>
    </Dialog>
  );
}
