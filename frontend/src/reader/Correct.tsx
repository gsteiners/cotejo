import { RefObject, useState } from 'react';
import { api } from '../api';
import { CloseButton } from '../icons';
import { tr } from '../lang';
import { times } from '../maps/shared';
import { href } from '../route';
import type { DocumentInfo, WaitingTexts } from '../types';
import { ErrorNote, useAction, useData } from '../ui';
import { AskRescan, canAsk, useRescans } from '../views/Rescan';
import { Piece, WordForm, near } from './Words';
import { useBeside } from './beside';
import type { Range } from './text';

/** The text of a scanned PDF is corrected in its copy, and the one on the screen stays as it is until the copy takes the place of the file. */
const later = (inPlace: boolean) => (inPlace ? tr`A busca e as citações só mudam em “Atualizar no Zotero…”.` : tr`A busca e as citações só mudam em “Trocar no Zotero…”.`);

/**
 * The form that corrects the words selected in a page, beside them. Where the text of the page was never done again there is no copy to correct, and it offers
 * that instead. `onTyped` says whether something written would be lost, and `onDone` gets what to tell the user.
 */
export function Correct({ work, doc, range, inPlace, view, onTyped, onDone, onClose }: {
  work: number; doc: DocumentInfo; /** Inside one page. */ range: Range; inPlace: boolean; view: RefObject<HTMLElement | null>;
  onTyped: (typed: boolean) => void; onDone: (said: string) => void; onClose: () => void;
}) {
  const [num, start] = range[0], end = range[1][1];
  const box = useBeside(view, onClose);
  const known = useRescans();
  const [asking, setAsking] = useState(false);
  const { busy, error, run } = useAction();
  const all = known.data, job = all?.works[work], ready = job?.state === 'ready';
  const going = job?.state === 'waiting' || job?.state === 'working';
  const there = useData(() => (ready ? api.textSelected(work, num, start, end) : Promise.resolve(null)), [ready, work, num, start, end]);
  const words = there.data?.words ?? [];
  const sheet = doc.pages[num - 1];
  const fix = words.length === 1 ? words[0].fix : null;
  const act = (change: () => Promise<unknown>, said: string) => run(async () => { await change(); onDone(said); });
  const whole = <a className="link" href={href('biblioteca', 'texto', { obra: work, aba: 'pagina', p: num })}>{tr`Ver a página inteira`}</a>;
  return (
    <div ref={box} role="group" aria-label={tr`Corrigir o texto`} data-writing className="card fixed z-30 shadow-lg p-3 w-80 max-w-[calc(100vw-16px)] max-h-[70vh] overflow-y-auto">
      <div className="flex items-center gap-2 mb-2">
        <h2 className="font-semibold flex-1">{tr`Corrigir o texto`}</h2>
        <CloseButton name={tr`Fechar sem guardar (Esc)`} onClick={onClose} />
      </div>
      <ErrorNote>{known.error || there.error || error}</ErrorNote>
      {!all || ready && !there.data ? !known.error && !there.error && <p className="text-muted" role="status">{tr`Procurando estas palavras na cópia…`}</p>
        : going ? <p className="text-xs">{tr`O texto desta obra está sendo refeito agora. Dá para corrigir as palavras quando terminar.`}</p>
        : !there.data?.redone ? (
          <div className="text-xs space-y-2">
            <p>{tr`O texto desta página não foi refeito: é o de antes.`} {tr`As palavras dela só podem ser corrigidas depois de refeita.`}</p>
            {canAsk(all, work) && <button className="btn" onClick={() => setAsking(true)}>{tr`Refazer esta página…`}</button>}
          </div>
        ) : !words.length ? <p className="text-xs">{tr`A cópia não tem nenhuma palavra neste lugar. Na página inteira, escreva a que falta junto da vizinha.`} {whole}</p> : (
          <WordForm words={words} busy={busy} onTyped={onTyped} onBack={fix ? () => act(() => api.takeBackOfText(work, fix), tr`Correção desfeita.`) : undefined}
            onSave={(text, note) => act(() => api.sayOfText(work, num, words.map((w) => w.box), text, note), `${tr`Guardado.`} ${later(inPlace)}`)}>
            <Piece id={doc.id} page={num} area={near(words.map((w) => w.box), [num, '', sheet.width, sheet.height], [30, 6])} words={words.map((w) => w.box)} scale={2} />
          </WordForm>
        )}
      {!!words.length && <p className="text-xs text-muted mt-3">{later(inPlace)} {whole}</p>}
      {asking && <AskRescan id={work} page={num} known={known} onClose={(asked) => { setAsking(false); if (asked) onDone(tr`A página está na fila. Quando a cópia ficar pronta, dá para corrigir as palavras dela.`); }} />}
    </div>
  );
}

/** How many corrections the file does not have yet, over the lists of the panel. */
export function WaitingWords({ work, now: { waiting, in_place }, onPut }: { work: number; now: WaitingTexts; onPut: () => void }) {
  if (!waiting.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 border-b border-line text-xs shrink-0">
      <span className="flex-1 min-w-40">{times(waiting.length, tr`correção sua ainda não está no PDF`, tr`correções suas ainda não estão no PDF`)}. <a className="link" href={href('biblioteca', 'texto', { obra: work, aba: 'duvidas', grupo: 'ditas' })}>{tr`Ver quais`}</a></span>
      <button className="btn" onClick={onPut}>{in_place ? tr`Atualizar no Zotero…` : tr`Trocar no Zotero…`}</button>
    </div>
  );
}
