import { useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { tr } from '../lang';
import { Dialog, ErrorNote, useAction } from '../ui';
import { CardWork, asCopied, byCode, byWork } from './draw';
import { EMBEDDED, MOST, allOf, gather } from './gather';

/** From how many on the drawing gets hard to use. */
const MANY = 60;

/** Leaves the cards in the clipboard, and says how many crops went without their picture. */
const put = async (works: CardWork[], groups = byWork(works)) => {
  const { drawn, without } = await gather(works, groups);
  await navigator.clipboard.writeText(asCopied(drawn));
  return without;
};

/** Copies a highlight, or a citation, as a card, and gives what to say to the user. */
export async function copyCard(id: number, citation = false): Promise<string> {
  const { works } = await (citation ? api.cards([], [id]) : api.cards([id]));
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
          <p>{tr`Para colar no Excalidraw. Em cada cartão, o trecho abre o destaque no Cotejo, a referência o abre no Zotero, e a última linha, no leitor do tablet ou do celular.`}</p>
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
