import { useEffect, useRef, useState } from 'react';
import { useShared } from '../App';
import { api } from '../api';
import { tr } from '../lang';
import { TextsDialog, redone } from '../reader/Texts';
import { href } from '../route';
import { announce } from '../sync';
import type { Exchange, ExchangeStep } from '../types';
import { Dialog, ErrorNote, Fold, Loading, useAction, useData } from '../ui';
import type { useRescans } from './Rescan';
import { at, mb } from './Tablet';

type Known = ReturnType<typeof useRescans>;

const STEPS: Record<ExchangeStep, string> = {
  preparing: tr`Preparando a cópia…`, keeping: tr`Guardando o original…`, placing: tr`Copiando o PDF novo para a pasta do Zotero…`, replacing: tr`Trocando o arquivo…`,
  reading: tr`Lendo a obra com o texto novo…`, back_placing: tr`Copiando o original para a pasta do Zotero…`, back_replacing: tr`Devolvendo o original…`, back_reading: tr`Lendo a obra com o texto de antes…`,
};
/** Zotero keeps an index of its own for its search, which does not follow the file. */
const REINDEX = tr`Para a busca do Zotero acompanhar o arquivo, clique lá na obra com o botão direito e escolha “Reindexar item”.`;

/** The highlights still have the text of before: the window that updates them, without going to the Reader. */
function Texts({ id }: { id: number }) {
  const { exchanged, watchOutbox } = useShared();
  const texts = useData(() => api.staleTexts(id), [id, exchanged]);
  const work = useData(() => api.work(id), [id, exchanged]);
  const highlights = useData(() => api.highlights(id), [id, exchanged]);
  const [open, setOpen] = useState(false);
  const { busy, error, run } = useAction();
  const count = redone(texts.data);
  if (!count || !work.data || !highlights.data) return <ErrorNote>{texts.error}</ErrorNote>;
  return (
    <>
      <p>{count === 1 ? tr`1 destaque ainda tem o texto do PDF antigo.` : tr`${count} destaques ainda têm o texto do PDF antigo.`}</p>
      <button className="btn btn-primary mt-2" onClick={() => setOpen(true)}>{tr`Atualizar o texto dos destaques…`}</button>
      {open && (
        <TextsDialog work={work.data} texts={texts.data!} highlights={highlights.data.items} busy={busy} error={error} onClose={() => setOpen(false)}
          onUpdate={(ids) => run(async () => {
            await api.updateTexts(ids);
            watchOutbox();
            announce({ what: 'marks', work: id });
            setOpen(false);
            await Promise.all([texts.reload(), highlights.reload()]);
          })} />
      )}
    </>
  );
}

const pages = (n: number) => (n === 1 ? tr`1 página com texto novo` : tr`${n} páginas com texto novo`);

/** What is in the way, what the user has to know, the last click and, after it, how it goes and what is left to do in Zotero. `onClose` says whether it was done. */
export function ExchangeDialog({ id, back, again, known, onClose }: { id: number; back: boolean; /** The PDF there is already a copy of ours. */ again: boolean; known: Known; onClose: (done: boolean) => void }) {
  const { watchExchange } = useShared();
  const [asked, setAsked] = useState(false);
  const look = useData(() => api.lookAtExchange(id, back), [id, back]);
  const { busy, error, run } = useAction();
  const now = known.data?.exchanges[id];
  const going = asked && !!now?.running;
  const done = asked && !going && !busy && !error && !!now && !now.state && (!now.problem || !!now.done !== back); // the problem may be only of the reading
  const begin = () => run(async () => {
    const state = await (back ? api.undoExchange(id) : api.exchange(id));
    known.set(state);
    watchExchange(state);
    setAsked(true);
  });
  const lookAgain = () => { setAsked(false); look.reload(); };
  const l = look.data;
  return (
    <Dialog title={back ? tr`Desfazer a troca` : again ? tr`Atualizar o PDF no Zotero` : tr`Trocar o PDF no Zotero`} onClose={() => onClose(done)}>
      <div className="space-y-3 text-sm">
        {going ? (
          <div role="status">
            <p>{STEPS[now!.state as ExchangeStep]}</p>
            <progress className="w-full my-1" aria-label={tr`Andamento da troca`} />
            <p className="text-xs text-muted">{tr`Um livro grande leva alguns minutos. Você pode fechar esta janela e usar o resto do programa.`}</p>
          </div>
        ) : done ? (
          <>
            <p role="status">{back ? tr`Pronto: o original voltou para o Zotero, e a obra foi lida de novo.` : again ? tr`Pronto: o PDF do Zotero já tem as suas correções, e a obra foi lida de novo.` : tr`Pronto: o Zotero já usa o PDF com o texto refeito, e a obra foi lida de novo.`}</p>
            <ErrorNote>{now!.problem}</ErrorNote>
            <p>{REINDEX}</p>
            {!back && <Texts id={id} />}
          </>
        ) : asked && now ? (
          <>
            <ErrorNote>{now.problem || tr`A troca não terminou.`}</ErrorNote>
            <div className="flex justify-end"><button className="btn" onClick={lookAgain}>{tr`Ver de novo`}</button></div>
          </>
        ) : !l ? <Loading error={look.error} /> : (
          <>
            <p>{back
              ? tr`O original, com ${mb(l.new_size)}, volta para o lugar do PDF “${l.file}”, e a obra é lida de novo. O texto antigo volta também à busca e às citações, e as suas correções são levadas para ele.`
              : l.again ? tr`A cópia com as suas novas correções, com ${mb(l.new_size)}, toma o lugar do PDF “${l.file}”, na pasta dos anexos do Zotero. O nome e o anexo continuam os mesmos.`
              : tr`A cópia com o texto refeito, com ${mb(l.new_size)}, toma o lugar do PDF “${l.file}”, na pasta dos anexos do Zotero. O nome e o anexo continuam os mesmos.`}</p>
            {!back && <p>{l.again ? tr`O primeiro original continua guardado, e é ele que volta se você desfizer. A obra é lida de novo, e as suas correções vão para o texto novo.`
              : tr`O original (${mb(l.size)}) fica guardado, e dá para desfazer. Depois da troca a obra é lida de novo, e as suas correções vão para o texto novo.`}</p>}
            {l.blocks.length > 0 && (
              <div role="alert" className="error">
                <p>{tr`Falta resolver antes:`}</p>
                <ul className="list-disc pl-5">{l.blocks.map((b, n) => <li key={n}>{b.message}</li>)}</ul>
              </div>
            )}
            {l.warnings.length > 0 && (
              <div className="border border-line rounded p-3">
                <p className="font-semibold">{tr`Antes de continuar`}</p>
                <ul className="list-disc pl-5 mt-1 space-y-1">{l.warnings.map((w) => <li key={w.id}>{w.message}</li>)}</ul>
              </div>
            )}
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2">
              {l.blocks.length > 0 && <button className="btn mr-auto" onClick={look.reload}>{tr`Ver de novo`}</button>}
              <button className="btn" data-first onClick={() => onClose(false)}>{tr`Cancelar`}</button>
              <button className="btn btn-primary" disabled={busy || !!l.blocks.length} onClick={begin}>{busy ? tr`Conferindo…` : back ? tr`Devolver o original` : l.again ? tr`Atualizar o PDF` : tr`Trocar o PDF`}</button>
            </div>
          </>
        )}
      </div>
    </Dialog>
  );
}

/** Whether there is something to say of the exchange of a work. */
export const isShown = (x?: Exchange) => !!x && (x.running || x.halfway || !!x.done || !!x.problem);

/** The part of the panel of a work: the button, how it goes, and the way back. `ready`: there is a copy that is not there yet; `unsent`: one is there, and lacks corrections in that many pages. */
export function ExchangeOf({ id, known, ready, unsent }: { id: number; known: Known; ready: boolean; unsent: number }) {
  const { exchanged, watchExchange } = useShared();
  const [open, setOpen] = useState<'go' | 'again' | 'back' | null>(null);
  const { busy, error, run } = useAction();
  const { reload } = known;
  const first = useRef(true);
  useEffect(() => { if (first.current) first.current = false; else reload(); }, [exchanged, reload]);
  const x = known.data?.exchanges[id];
  if (!ready && !isShown(x)) return null;
  const again = () => run(async () => { const state = await (x!.back ? api.undoExchange(id) : api.exchange(id)); known.set(state); watchExchange(state); });
  return (
    <div className="text-xs mt-2">
      {x?.running && <p role="status" className="text-accent">{STEPS[x.state as ExchangeStep]}</p>}
      {x?.done && !x.running && (
        <>
          <p>{tr`O PDF do Zotero é a cópia com o texto refeito, desde ${at(x.done.at)}.`} {x.done.kept ? tr`O original está guardado.` : tr`O original foi apagado, e não dá mais para desfazer nem corrigir o texto.`}</p>
          {unsent > 0 && x.done.kept && <p className="mt-1">{tr`O Zotero ainda não tem ${pages(unsent)} depois disso. A busca e as citações também só mudam quando você o atualizar.`}</p>}
          <p className="text-muted mt-1">{REINDEX}</p>
        </>
      )}
      {!x?.running && <ErrorNote>{x?.problem || error}</ErrorNote>}
      {!x?.running && (
        <div className="flex flex-wrap gap-2 mt-2">
          {x?.halfway ? <button className="btn" disabled={busy} onClick={again}>{tr`Tentar de novo`}</button> : (
            <>
              {ready && <button className="btn btn-primary" onClick={() => setOpen('go')}>{tr`Trocar no Zotero…`}</button>}
              {unsent > 0 && x?.done?.kept && <button className="btn btn-primary" onClick={() => setOpen('again')}>{tr`Atualizar no Zotero…`}</button>}
              {x?.done?.kept && <button className="btn" onClick={() => setOpen('back')}>{tr`Desfazer a troca…`}</button>}
            </>
          )}
        </div>
      )}
      {open && <ExchangeDialog id={id} back={open === 'back'} again={open === 'again'} known={known} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** The originals that are kept, for the settings. Only here can they be deleted, and only one each time. */
export function Originals({ onLeave }: { onLeave: () => void }) {
  const { refresh } = useShared();
  const { data, error, set } = useData(api.originals, []);
  const deleting = useAction();
  if (!data?.items.length) return error ? <ErrorNote>{error}</ErrorNote> : null;
  return (
    <Fold id="config.originais" title={tr`PDFs originais guardados`} says={mb(data.size)}>
      <p className="text-muted text-xs wrap-anywhere">{tr`Os de antes de cada troca no Zotero. O programa nunca os apaga sozinho. Estão em ${data.folder}.`}</p>
      <ErrorNote>{deleting.error}</ErrorNote>
      <ul className="mt-2 text-xs">
        {data.items.map((o) => (
          <li key={o.id} className="flex gap-3 items-center py-1.5 border-b border-line last:border-0">
            <span className="min-w-0 flex-1">
              {o.work_id ? <a className="link block truncate" title={o.title} href={href('biblioteca', o.work_id)} onClick={onLeave}>{o.title}</a> : <span className="block truncate" title={o.title}>{o.title}</span>}
              <span className="text-muted">{at(o.at)} · {mb(o.size)} · {o.needed ? tr`dá para desfazer a troca` : tr`o Zotero já usa este mesmo arquivo`}</span>
            </span>
            <button type="button" className="btn btn-danger" disabled={deleting.busy || o.busy} aria-label={tr`Apagar o original de “${o.title}”`}
              onClick={() => confirm(o.needed ? tr`Apagar o original de “${o.title}”? Sem ele, não dá mais para desfazer a troca nem corrigir o texto. O arquivo que está no Zotero não é tocado.` : tr`Apagar esta cópia do original de “${o.title}”? O arquivo que está no Zotero não é tocado.`)
                && deleting.run(async () => { set(await api.deleteOriginal(o.id)); await refresh(); })}>{tr`Apagar`}</button>
          </li>
        ))}
      </ul>
    </Fold>
  );
}
