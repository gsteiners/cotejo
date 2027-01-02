import { useEffect, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { LOCALE, tr } from '../lang';
import { href } from '../route';
import { PageName, Rescan, RescanOffer, RescanResult, Rescans as All, pageLabel } from '../types';
import { times } from '../maps/shared';
import { ExchangeOf, isShown } from './Exchange';
import { Dialog, ErrorNote, Loading, useAction, useData, useSettled } from '../ui';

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
  const all = r.redone === r.pages ? (r.judge === 'model' ? tr`Todas as páginas, com o modelo` : tr`Todas as páginas, com o Windows`) : r.judge === 'model' ? tr`As páginas refeitas, com o modelo` : tr`As páginas refeitas, com o Windows`;
  const rows = ([['score', tr`Texto`], ['notes', tr`Notas`], ['all', all]] as const)
    .filter(([k]) => r.before[k] != null && r.after[k] != null);
  if (!rows.length) return null;
  return (
    <table className="text-xs mt-1 tabular-nums">
      <thead className="text-muted"><tr><th className="text-left font-normal pr-3">{tr`Palavras que batem com a imagem`}</th><th className="font-normal pr-3">{tr`Antes`}</th><th className="font-normal">{tr`Depois`}</th></tr></thead>
      <tbody>{rows.map(([k, name]) => <tr key={k}><td className="pr-3">{name}</td><td className="text-right pr-3">{percent(r.before[k]!)}</td><td className="text-right">{percent(r.after[k]!)}</td></tr>)}</tbody>
    </table>
  );
}

const named = (pages: PageName[]) => `${pages.slice(0, 12).map(pageLabel).join(', ')}${pages.length > 12 ? ` ${tr`e mais ${pages.length - 12}`}` : ''}`;

/** The pages that were asked for and stayed as they were, and why. */
export function NotDone({ r }: { r: RescanResult }) {
  return (
    <>
      {!!r.worse?.length && <p className="text-xs mt-1">{tr`O texto novo saiu pior que o antigo em ${times(r.worse.length, tr`página, que ficou como estava`, tr`páginas, que ficaram como estavam`)}:`} {named(r.worse)}</p>}
      {!!r.left?.length && <p className="text-xs mt-1">{tr`Não dá para refazer o texto de ${times(r.left.length, tr`página, por não ser uma imagem ou por ter texto à vista`, tr`páginas, por não serem imagens ou por terem texto à vista`)}:`} {named(r.left)}</p>}
    </>
  );
}

/** `open`: its words may be corrected, which needs the original once the copy is in Zotero. */
function Ready({ id, r, inPlace, open }: { id: number; r: RescanResult; inPlace: boolean; open: boolean }) {
  return (
    <>
      {!inPlace && <p className="text-xs">{tr`A cópia está pronta: só o texto invisível mudou. O arquivo do Zotero continua como era, e a obra ainda usa o texto antigo.`}</p>}
      <Compared r={r} />
      <NotDone r={r} />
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
export const isRescanned = (known: Known, id: number, scanned: boolean) => !!known.data && (!!known.data.works[id] || scanned || isShown(known.data.exchanges[id]));

/** Whether the text of a work, or more of it, may be asked for now. Once a copy is in Zotero, it is written from the original that is kept. */
export function canAsk(all: All, id: number) {
  const job = all.works[id], x = all.exchanges[id];
  if (x?.running || job?.state === 'waiting' || job?.state === 'working') return false;
  if (job?.in_place) return !!x?.done?.kept && (job.state !== 'ready' || !!job.result && job.copied < job.result.pages);
  return job ? job.state !== 'ready' || job.outdated || !job.model || !!job.result && job.copied < job.result.pages : !x?.done;
}

/** Of the panel of a work, under the quality of its text. */
export function RescanOf({ id, known, scanned }: { id: number; known: Known; scanned: boolean }) {
  const { busy, error, run } = useAction();
  const [asking, setAsking] = useState(false);
  const all = known.data, job = all?.works[id];
  if (!all || !isRescanned(known, id, scanned)) return known.error && scanned ? <ErrorNote>{known.error}</ErrorNote> : null;
  const going = job?.state === 'waiting' || job?.state === 'working';
  const exchanging = !!all.exchanges[id]?.running;
  const discard = () => confirm(job && job.state !== 'ready' && job.copied > 0 ? tr`Desistir de refazer mais páginas? A cópia que já existe fica como está.` : job?.state === 'ready' ? tr`Apagar a cópia com o texto refeito${!!job.fixes && tr`, e o que você já conferiu nela`}? O arquivo do Zotero não é tocado.${job.in_place && ` ${tr`Mas, para corrigir mais o texto, será preciso desfazer a troca e refazê-lo.`}`}` : tr`Desistir de refazer o texto? O que já foi lido é apagado, e o arquivo do Zotero não é tocado.`)
    && run(async () => known.set(await api.dropRescan(id)));
  return (
    <section>
      {(job || isShown(all.exchanges[id])) && <h4 className="font-semibold mb-1">{tr`Texto refeito`}</h4>}
      {going && <Progress job={job} />}
      {going && all.problem && <p className="text-xs text-muted">{all.problem}</p>}
      {job?.state === 'ready' && job.result && <Ready id={id} r={job.result} inPlace={job.in_place} open={!exchanging && (!job.in_place || !!all.exchanges[id]?.done?.kept)} />}
      {job?.outdated && <p className="text-xs text-bad">{tr`O arquivo do Zotero mudou depois desta cópia: refaça-a.`}</p>}
      {job && !going && job.problem && <p className="text-xs text-bad">{job.problem}</p>}
      {job?.state === 'refused' && job.result && <Compared r={job.result} />}
      {job?.state === 'failed' && <p className="text-xs text-muted">{tr`O que já foi lido está guardado, e dá para continuar de onde parou.`}</p>}
      <ExchangeOf id={id} known={known} ready={job?.state === 'ready' && !job.outdated && !job.in_place} unsent={job?.in_place ? job.unsent : 0} />
      <ErrorNote>{error}</ErrorNote>
      <div className="flex flex-wrap gap-2 mt-2">
        {(job || scanned) && canAsk(all, id) && <button className="btn" disabled={busy} title={tr`Lê de novo as imagens das páginas e escreve o texto numa cópia do PDF`} onClick={() => setAsking(true)}>{job?.state === 'failed' ? tr`Continuar…` : job?.state === 'ready' && !job.outdated && job.copied < (job.result?.pages ?? 0) ? tr`Refazer outras páginas…` : tr`Refazer o texto…`}</button>}
        {going && <button className="btn" disabled={busy} onClick={() => run(async () => known.set(await api.pauseRescan(id, !job.paused)))}>{job.paused ? tr`Continuar` : tr`Pausar`}</button>}
        {job && !exchanging && <button className="btn btn-danger" disabled={busy} onClick={discard}>{going || job.state === 'failed' ? tr`Desistir` : tr`Apagar a cópia`}</button>}
      </div>
      {asking && <AskRescan id={id} known={known} onClose={() => setAsking(false)} />}
    </section>
  );
}

type Which = 'bad' | 'these' | 'whole';

/** Asks which pages, and who reads them. With `page`, it opens with that one chosen. */
export function AskRescan({ id, page, known, onClose }: { id: number; page?: number; known: Known; onClose: (asked: boolean) => void }) {
  const { data: o, error } = useData(() => api.rescanOffer(id), [id]);
  return <Dialog title={tr`Refazer o texto`} onClose={() => onClose(false)}>{!o ? <Loading error={error} /> : <Choice id={id} o={o} page={page} known={known} onClose={onClose} />}</Dialog>;
}

function Choice({ id, o, page, known, onClose }: { id: number; o: RescanOffer; page?: number; known: Known; onClose: (asked: boolean) => void }) {
  const linux = useShared().system === 'linux';
  const job = known.data?.works[id];
  const nameOf = (n: number) => pageLabel({ page_num: n, printed_page: o.printed[n] });
  const bad = o.bad.filter((n) => !o.done.includes(n));
  const [first] = useState(() => (page ? [page] : o.asked));
  const [filled] = useState(() => first.map((n) => nameOf(n).replace(/^p\. /, '')).join(', '));
  const [which, setWhich] = useState<Which>(first.length ? 'these' : bad.length ? 'bad' : o.done.length ? 'these' : 'whole');
  const [said, setSaid] = useState(filled);
  const [withModel, setWithModel] = useState(false);
  const action = useAction();
  const settled = useSettled(said, 300);
  const { data: found, error } = useData(async () => (settled === filled ? { pages: first, unknown: [] } : settled.trim() ? api.pagesNamed(id, settled) : { pages: [], unknown: [] }), [id, settled]);
  const these = (found?.pages ?? []).filter((n) => !o.done.includes(n)), again = (found?.pages.length ?? 0) - these.length;
  const count = which === 'whole' ? o.pages - (withModel ? 0 : o.done.length) : which === 'bad' ? bad.length : these.length;
  const alone = which !== 'whole' && !o.windows && !withModel; // nobody to say whether each page came out better
  const waits = which === 'these' && (settled !== said || !found || !!found.unknown.length || !these.length);
  const start = () => action.run(async () => { known.set(await api.rescan(id, withModel, which === 'whole' ? null : which === 'bad' ? bad : these)); onClose(true); });
  return (
    <form className="space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); if (!waits && !alone && !o.problem) start(); }}>
      <fieldset className="space-y-2">
        <legend className="label">{tr`Quais páginas`}</legend>
        {bad.length > 0 && (
          <label className="flex gap-2 items-start">
            <input type="radio" name="which" className="mt-1" checked={which === 'bad'} onChange={() => setWhich('bad')} />
            <span>{tr`As páginas ruins`} <span className="text-muted">({bad.length.toLocaleString(LOCALE)})</span><small className="block text-muted">{named(bad.map((n) => ({ page_num: n, printed_page: o.printed[n] ?? '' })))}</small></span>
          </label>
        )}
        <div className="flex gap-2 items-start">
          <input id="these" type="radio" name="which" className="mt-1" checked={which === 'these'} onChange={() => setWhich('these')} />
          <div className="flex-1">
            <label htmlFor="these">{tr`Estas páginas:`}</label>{' '}
            <input className="input w-56 max-w-full" aria-label={tr`Páginas a refazer`} placeholder="16-17, 110, 150" value={said} onFocus={() => setWhich('these')} onChange={(e) => setSaid(e.target.value)} />
            <small className="block text-muted">{tr`Pelo número impresso ou, sem ele, pelo do PDF (3 do PDF).`}</small>
            {which === 'these' && said.trim() !== '' && (
              <small className="block" role="status">
                {error && <span className="text-bad">{error} </span>}
                {these.length > 0 && <>{times(these.length, tr`página`, tr`páginas`)}: {named(these.map((n) => ({ page_num: n, printed_page: o.printed[n] ?? '' })))} </>}
                {again > 0 && <span className="text-muted">{times(again, tr`já foi refeita`, tr`já foram refeitas`)}. </span>}
                {!!found?.unknown.length && <span className="text-bad">{tr`Não achei: ${found.unknown.join(', ')}.`}</span>}
              </small>
            )}
          </div>
        </div>
        {!(job?.in_place && !job.chosen) && (
          <label className="flex gap-2 items-start">
            <input type="radio" name="which" className="mt-1" checked={which === 'whole'} onChange={() => setWhich('whole')} />
            <span>{tr`O livro inteiro`} <span className="text-muted">({tr`${o.pages.toLocaleString(LOCALE)} páginas`})</span></span>
          </label>
        )}
      </fieldset>
      <p>{tr`O programa lê de novo as imagens destas páginas e escreve o texto numa cópia do PDF, que ocupa cerca de ${mb(o.size)}. A página que sair pior fica com o texto antigo. O arquivo do Zotero não é tocado, e nada muda na obra.`}</p>
      {o.done.length > 0 && which !== 'whole' && <p>{times(o.done.length, tr`página já refeita continua na cópia, com o que você corrigiu nela.`, tr`páginas já refeitas continuam na cópia, com o que você corrigiu nelas.`)}</p>}
      {alone ? <p className="text-bad">{linux ? tr`Para refazer só algumas páginas, é preciso um modelo que leia imagens: sem ele, não há quem diga se cada uma ficou melhor.` : tr`O leitor do Windows não está neste computador. Para refazer só algumas páginas, é preciso ele ou o modelo: sem um deles, não há quem diga se cada uma ficou melhor.`}</p>
        : <p>{o.windows ? tr`O Tesseract lê as páginas, e o leitor do Windows confere.` : withModel ? tr`O Tesseract lê as páginas, e o modelo confere.` : linux ? tr`Só o Tesseract vai ler as páginas, e não há quem confira.` : tr`Só o Tesseract vai ler as páginas: o leitor do Windows não está neste computador, e não há quem confira.`}</p>}
      {o.model ? (
        <label className="flex gap-2 items-start">
          <input type="checkbox" className="mt-1" checked={withModel} onChange={(e) => setWithModel(e.target.checked)} />
          <span>{o.service ? tr`Usar também o modelo ${o.model}, pela internet` : tr`Usar também o modelo ${o.model}, neste computador`}<small className="block text-muted">{tr`Com três leitores, uma palavra é corrigida quando os outros dois concordam contra o Tesseract. Sem o modelo, as diferenças só ficam anotadas como dúvidas.`}{' '}
            {o.service ? tr`As imagens destas páginas são enviadas ao ${o.service}, e cada página é um pedido pago.` : tr`Demora muito mais, e a placa de vídeo fica ocupada.`}</small></span>
        </label>
      ) : <p className="text-xs text-muted">{tr`Com um modelo que leia imagens, escolhido nas configurações, um terceiro leitor desempataria as diferenças.`}</p>}
      {count > 0 && <p>{tr`Deve levar cerca de ${lasting(o.rest_seconds + count * (withModel ? o.page_seconds_with_model : o.page_seconds))}; o tempo certo aparece depois das primeiras páginas. Você pode usar o programa, pausar, ou fechá-lo e continuar depois.`}</p>}
      <ErrorNote>{o.problem || action.error}</ErrorNote>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={() => onClose(false)}>{tr`Cancelar`}</button>
        <button className="btn btn-primary" data-first disabled={action.busy || !!o.problem || alone || waits}>{tr`Começar`}</button>
      </div>
    </form>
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
