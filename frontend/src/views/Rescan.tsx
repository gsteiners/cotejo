import { useEffect, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { LOCALE, tr } from '../lang';
import { href } from '../route';
import { Rescan, RescanResult } from '../types';
import { ExchangeOf, isShown } from './Exchange';
import { Dialog, ErrorNote, Loading, useAction, useData } from '../ui';

const DOING = {
  '': tr`Começando…`, looking: tr`Vendo se o arquivo pode ser refeito…`, reading: tr`Lendo as páginas…`,
  building: tr`Montando a cópia…`, checking: tr`Conferindo se só o texto mudou na cópia…`,
  counting: tr`Contando as citações, antes e depois…`,
};
const percent = (part: number) => `${(part * 100).toLocaleString(LOCALE, { maximumFractionDigits: 1 })}%`;
const mb = (bytes: number) => `${Math.round(bytes / 2 ** 20).toLocaleString(LOCALE)} MB`;

function lasting(seconds: number) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return tr`${minutes} min`;
  const hours = Math.floor(minutes / 60), rest = minutes % 60;
  return rest ? tr`${hours} h ${rest} min` : tr`${hours} h`;
}

/** The works whose text is being done again, followed while there is something in the queue. */
export function useRescans() {
  const { counts } = useShared();
  const known = useData(api.rescans, [counts]); // `counts` is new after each `refresh`
  const { data, reload } = known;
  useEffect(() => {
    if (!data?.running) return;
    const timer = setTimeout(reload, 2000);
    return () => clearTimeout(timer);
  }, [data, reload]);
  return known;
}

type Known = ReturnType<typeof useRescans>;

function Progress({ job }: { job: Rescan }) {
  if (job.paused) return <p className="text-xs text-muted">{tr`Em pausa: ${job.pages ? tr`o que já foi lido fica guardado` : tr`ainda não começou`}.`}</p>;
  if (job.state === 'waiting') return <p className="text-xs text-muted" role="status">{tr`Na fila: uma obra é refeita por vez.`}</p>;
  return (
    <div className="text-xs text-muted" role="status">
      <p>{DOING[job.doing]}</p>
      {job.doing === 'reading' && (
        <>
          <progress className="w-full accent-accent" max={job.pages} value={job.done} aria-label={tr`Páginas lidas`} />
          <p>{tr`${job.done} de ${job.pages} páginas.`} {job.seconds_left != null && (job.measured ? tr`Faltam cerca de ${lasting(job.seconds_left)}.` : tr`Medindo quanto vai levar…`)}</p>
        </>
      )}
    </div>
  );
}

/** What the copy has of better, in the same pages measured before and in all of them. */
export function Compared({ r }: { r: RescanResult }) {
  const rows = ([['score', tr`Texto`], ['notes', tr`Notas`], ['all', r.judge === 'model' ? tr`Todas as páginas, com o modelo` : tr`Todas as páginas, com o Windows`]] as const)
    .filter(([k]) => r.before[k] != null && r.after[k] != null);
  if (!rows.length) return null;
  return (
    <table className="text-xs mt-1 tabular-nums">
      <thead className="text-muted"><tr><th className="text-left font-normal pr-3">{tr`Palavras que batem com a imagem`}</th><th className="font-normal pr-3">{tr`Antes`}</th><th className="font-normal">{tr`Depois`}</th></tr></thead>
      <tbody>{rows.map(([k, name]) => <tr key={k}><td className="pr-3">{name}</td><td className="text-right pr-3">{percent(r.before[k]!)}</td><td className="text-right">{percent(r.after[k]!)}</td></tr>)}</tbody>
    </table>
  );
}

/** `open`: its words may be corrected, which needs the original once the copy is in Zotero. */
function Ready({ id, r, inPlace, open }: { id: number; r: RescanResult; inPlace: boolean; open: boolean }) {
  return (
    <>
      {!inPlace && <p className="text-xs">{tr`A cópia está pronta: só o texto invisível mudou. O arquivo do Zotero continua como era, e a obra ainda usa o texto antigo.`}</p>}
      <Compared r={r} />
      <ul className="text-xs text-muted mt-1">
        <li>{r.redone === r.pages ? tr`${r.pages} páginas refeitas` : tr`${r.redone} de ${r.pages} páginas refeitas`} · {mb(r.size)}</li>
        <li>{tr`${r.changes} palavras corrigidas pelos outros leitores`} · {tr`${r.called} números de nota no texto`}</li>
        <li>{tr`${r.doubts} dúvidas, em que os leitores não concordam: ficou o que o Tesseract leu`}</li>
        {r.marks > 0 && <li>{tr`${r.marks_placed} de ${r.marks} destaques têm texto por baixo`}</li>}
      </ul>
      {open && (
        <>
          <a className="btn inline-block my-1" href={href('biblioteca', 'texto', { obra: id })}>{inPlace ? tr`Continuar a corrigir o texto` : tr`Conferir o texto`}</a>{' '}
          <a className="link text-xs ml-2" href={api.rescanned(id)} target="_blank" rel="noreferrer">{tr`Abrir a cópia`}</a>
        </>
      )}
    </>
  );
}

/** How the new text of a work is, in few words. */
export const saidOf = (j: Rescan) => (j.paused ? tr`em pausa` : j.state === 'waiting' ? tr`na fila` : j.state === 'working' ? (j.doing === 'reading' && j.pages ? percent(Math.floor((j.done / j.pages) * 100) / 100) : tr`em andamento`)
  : j.in_place ? (j.unsent ? tr`falta atualizar no Zotero` : tr`trocado no Zotero`) : j.state === 'ready' ? tr`cópia pronta` : tr`não foi feito`);

/** Whether there is something to say or to offer of the new text of a work. */
export const isRescanned = (known: Known, id: number, faulty: boolean) => !!known.data && (!!known.data.works[id] || faulty || isShown(known.data.exchanges[id]));

/** Of the panel of a work, under the quality of its text. `faulty` is when there is reason to offer it. */
export function RescanOf({ id, known, faulty }: { id: number; known: Known; faulty: boolean }) {
  const { busy, error, run } = useAction();
  const [asking, setAsking] = useState(false);
  const all = known.data, job = all?.works[id];
  if (!all || !isRescanned(known, id, faulty)) return known.error && faulty ? <ErrorNote>{known.error}</ErrorNote> : null;
  const going = job?.state === 'waiting' || job?.state === 'working';
  const exchanging = !!all.exchanges[id]?.running;
  const discard = () => confirm(job?.state === 'ready' ? tr`Apagar a cópia com o texto refeito${!!job.fixes && tr`, e o que você já conferiu nela`}? O arquivo do Zotero não é tocado.${job.in_place && ` ${tr`Mas, para corrigir mais o texto, será preciso desfazer a troca e refazê-lo.`}`}` : tr`Desistir de refazer o texto? O que já foi lido é apagado, e o arquivo do Zotero não é tocado.`)
    && run(async () => known.set(await api.dropRescan(id)));
  return (
    <section>
      {(job || isShown(all.exchanges[id])) && <h4 className="font-semibold mb-1">{tr`Texto refeito`}</h4>}
      {going && <Progress job={job} />}
      {going && all.problem && <p className="text-xs text-muted">{all.problem}</p>}
      {job?.state === 'ready' && job.result && <Ready id={id} r={job.result} inPlace={job.in_place} open={!exchanging && (!job.in_place || !!all.exchanges[id]?.done?.kept)} />}
      {job?.outdated && <p className="text-xs text-bad">{tr`O arquivo do Zotero mudou depois desta cópia: refaça-a.`}</p>}
      {(job?.state === 'refused' || job?.state === 'failed') && <p className="text-xs text-bad">{job.problem}</p>}
      {job?.state === 'refused' && job.result && <Compared r={job.result} />}
      {job?.state === 'failed' && <p className="text-xs text-muted">{tr`O que já foi lido está guardado, e dá para continuar de onde parou.`}</p>}
      <ExchangeOf id={id} known={known} ready={job?.state === 'ready' && !job.outdated && !job.in_place} unsent={job?.in_place ? job.unsent : 0} />
      <ErrorNote>{error}</ErrorNote>
      <div className="flex flex-wrap gap-2 mt-2">
        {!exchanging && !job?.in_place && (!job && faulty || job?.state === 'failed' || !!job && !going && (job.outdated || !!job.result && !job.model)) && <button className="btn" disabled={busy} title={tr`Lê de novo as imagens das páginas e escreve o texto numa cópia do PDF`} onClick={() => setAsking(true)}>{job?.state === 'failed' ? tr`Continuar…` : tr`Refazer o texto…`}</button>}
        {going && <button className="btn" disabled={busy} onClick={() => run(async () => known.set(await api.pauseRescan(id, !job.paused)))}>{job.paused ? tr`Continuar` : tr`Pausar`}</button>}
        {job && !exchanging && <button className="btn btn-danger" disabled={busy} onClick={discard}>{going || job.state === 'failed' ? tr`Desistir` : tr`Apagar a cópia`}</button>}
      </div>
      {asking && <Ask id={id} onClose={() => setAsking(false)} onAsked={async (withModel) => { known.set(await api.rescan(id, withModel)); setAsking(false); }} />}
    </section>
  );
}

function Ask({ id, onClose, onAsked }: { id: number; onClose: () => void; onAsked: (withModel: boolean) => Promise<void> }) {
  const { data: o, error } = useData(() => api.rescanOffer(id), [id]);
  const [withModel, setWithModel] = useState(false);
  const action = useAction();
  return (
    <Dialog title={tr`Refazer o texto`} onClose={onClose}>
      {!o ? <Loading error={error} /> : (
        <div className="space-y-3 text-sm">
          <p>{tr`O programa lê de novo as imagens das ${o.pages} páginas e escreve o texto numa cópia do PDF, que ocupa cerca de ${mb(o.size)}. O arquivo do Zotero não é tocado, e nada muda na obra.`}</p>
          <p>{o.windows ? tr`O Tesseract lê todas as páginas, e o leitor do Windows confere.` : tr`Só o Tesseract vai ler as páginas: o leitor do Windows não está neste computador, e não há quem confira.`}</p>
          {o.model ? (
            <label className="flex gap-2 items-start">
              <input type="checkbox" className="mt-1" checked={withModel} onChange={(e) => setWithModel(e.target.checked)} />
              <span>{o.service ? tr`Usar também o modelo ${o.model}, pela internet` : tr`Usar também o modelo ${o.model}, neste computador`}<small className="block text-muted">{tr`Com três leitores, uma palavra é corrigida quando os outros dois concordam contra o Tesseract. Sem o modelo, as diferenças só ficam anotadas como dúvidas.`}{' '}
                {o.service ? tr`As imagens das ${o.pages} páginas são enviadas ao ${o.service}, e cada página é um pedido pago.` : tr`Demora muito mais, e a placa de vídeo fica ocupada.`}</small></span>
            </label>
          ) : <p className="text-xs text-muted">{tr`Com um modelo que leia imagens, escolhido nas configurações, um terceiro leitor desempataria as diferenças.`}</p>}
          <p>{tr`Deve levar cerca de ${lasting(withModel ? o.seconds_with_model : o.seconds)}; o tempo certo aparece depois das primeiras páginas. Você pode usar o programa, pausar, ou fechá-lo e continuar depois.`}</p>
          <ErrorNote>{o.problem || action.error}</ErrorNote>
          <div className="flex justify-end gap-2">
            <button className="btn" onClick={onClose}>{tr`Cancelar`}</button>
            <button className="btn btn-primary" data-first disabled={action.busy || !!o.problem} onClick={() => action.run(() => onAsked(withModel))}>{tr`Começar`}</button>
          </div>
        </div>
      )}
    </Dialog>
  );
}

/** The part of the library about them. */
export function Rescans({ known }: { known: Known }) {
  const jobs = Object.entries(known.data?.works ?? {});
  if (!jobs.length) return null;
  return (
    <>
      <h3 className="text-sm mt-2">{tr`Textos refeitos`}</h3>
      <ul className="text-xs text-muted">
        {jobs.map(([id, j]) => <li key={id} className="flex gap-2"><a className="link truncate flex-1" title={j.title} href={href('biblioteca', Number(id))}>{j.title}</a><span className="shrink-0">{saidOf(j)}</span></li>)}
      </ul>
    </>
  );
}
