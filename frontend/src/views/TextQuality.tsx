import { useEffect } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { LOCALE, tr } from '../lang';
import { times } from '../maps/shared';
import { href } from '../route';
import { PagesOfWork, TextQuality, TextState, pageLabel } from '../types';
import { ErrorNote, useAction, useData } from '../ui';

const FAULTY = ['bad', 'fair', 'notes', 'none'] as const;
type Faulty = typeof FAULTY[number];

const NAMES: Record<TextState, string> = {
  bad: tr`texto ruim`, fair: tr`texto irregular`, notes: tr`notas irregulares`, none: tr`sem texto`, good: tr`texto bom`, digital: tr`PDF digital, sem imagem para comparar`,
};

const MEANING: Record<Faulty, string> = {
  bad: tr`O texto de dentro do PDF quase não corresponde ao que está impresso. A busca, os destaques e as citações desta obra não são de confiança.`,
  fair: tr`O texto de dentro do PDF tem erros em quase todas as páginas. Confira na imagem o que for copiar, e as citações.`,
  notes: tr`O corpo do texto está bom, mas o das notas tem muitos erros, e citações podem ter se perdido.`,
  none: tr`As páginas são só imagens. Sem texto, não há busca, destaque nem citação nesta obra.`,
};

export const percent = (part: number) => `${Math.round(part * 100)}%`;

export const isFaulty = (state?: TextState | '') => FAULTY.includes(state as Faulty);

/** Whether its pages are pictures, whose text may be done again. */
export const isScanned = (known: Known, id: number) => !['', 'digital'].includes(known.data?.works[id]?.state ?? '');

/** Pages that seem bad count only in a book that has text: in one without it, that is already said. */
const badOf = (work?: TextQuality, pages?: PagesOfWork) => (work?.state === 'none' ? 0 : pages?.seem_bad.length ?? 0);
const seemBad = (n: number) => times(n, tr`página parece ilegível`, tr`páginas parecem ilegíveis`);

/** Whether a book has pages with a bad text, however good the others are. */
export const hasBadPages = (known: Known, id: number) => badOf(known.data?.works[id], known.data?.by_page[id]) > 0;

/** What the list of works says of one, only when there is something to know. */
export const faultOf = (known: Known, id: number) => {
  const work = known.data?.works[id], bad = badOf(work, known.data?.by_page[id]);
  return [isFaulty(work?.state) && NAMES[work!.state as Faulty], bad > 0 && seemBad(bad)].filter(Boolean).join('; ');
};

/** What its panel says, also of a good one. */
export const textOf = (known: Known, id: number) => {
  const state = known.data?.works[id]?.state, fault = faultOf(known, id);
  return state === 'digital' ? tr`PDF digital` : state === 'good' ? [NAMES.good, fault].filter(Boolean).join('; ') : fault;
};

/** How good the text of the PDFs is, followed while they are being measured. */
export function useTextQuality() {
  const { counts, reading } = useShared();
  const waiting = reading?.waiting ?? 0;
  const known = useData(api.textQuality, [counts, reading?.read, !waiting]); // `counts` is new after each `refresh`, as when the settings are saved
  const { data, reload } = known;
  useEffect(() => {
    if (!data?.running && (!data?.waiting || waiting)) return;
    const timer = setTimeout(reload, 3000);
    return () => clearTimeout(timer);
  }, [data, reload, waiting]);
  return known;
}

export type Known = ReturnType<typeof useTextQuality>;

function Settings() {
  const { openSettings } = useShared();
  return <button className="link" onClick={() => openSettings('text')}>{tr`Abrir as configurações`}</button>;
}

/** Which works the list is limited to: those with a bad text, or with some pages that have it. */
export type Shown = '' | 'faulty' | 'pages';

/** The part of the library about it: in how many works there is something wrong, and what is still being measured. */
export function Qualities({ known, shown, onShow }: { known: Known; shown: Shown; onShow: (which: Shown) => void }) {
  const { data: q, error } = known;
  const paged = Object.keys(q?.by_page ?? {}).filter((id) => hasBadPages(known, Number(id))).length;
  const faulty = Object.values(q?.works ?? {}).filter((w) => isFaulty(w.state)).length;
  if (!error && (!q || !(q.on || q.waiting || Object.keys(q.works).length))) return null;
  return (
    <>
      <h2 className="font-semibold mt-6 mb-1">{tr`Texto dos PDFs`}</h2>
      <ErrorNote>{error}</ErrorNote>
      {(faulty > 0 || shown === 'faulty') && <button className="link text-left block" aria-pressed={shown === 'faulty'} onClick={() => onShow(shown === 'faulty' ? '' : 'faulty')}>{faulty === 1 ? tr`1 obra com texto ruim ou irregular` : tr`${faulty} obras com texto ruim ou irregular`}</button>}
      {(paged > 0 || shown === 'pages') && <button className="link text-left block" aria-pressed={shown === 'pages'} onClick={() => onShow(shown === 'pages' ? '' : 'pages')}>{paged === 1 ? tr`1 obra com páginas que parecem ilegíveis` : tr`${paged} obras com páginas que parecem ilegíveis`}</button>}
      {q && (q.problem ? <p className="text-xs text-muted">{tr`Não dá para saber quais têm um texto ruim.`} {q.problem} <Settings /></p>
        : q.waiting ? <p className="text-xs text-muted mt-1" role="status">{q.measuring ? tr`Comparando com as imagens: ${q.measuring}.` : tr`Comparando com as imagens.`} {q.waiting === 1 ? tr`Falta 1.` : tr`Faltam ${q.waiting}.`}</p>
        : !faulty && !paged && <p className="text-xs text-muted">{tr`Nenhum dos medidos tem o texto ruim.`}</p>)}
    </>
  );
}

/** Whether there is something to say of the text of a work. */
export const isMeasured = (known: Known, id: number) => !!known.data && (known.data.queued_works.includes(id) || !!known.data.works[id]);

const MANY = 30;

/** The pages of a work that seem to have a bad text, and the comparing of all of them with their pictures, which the user asks for. */
export function CheckingPages({ id, known, listed }: { id: number; known: Known; /** With the pages, and the way to the screen that shows them. */ listed?: boolean }) {
  const { busy, error, run } = useAction();
  const q = known.data, pages = q?.by_page[id], check = pages?.check;
  if (!q || !q.works[id] || ['', 'digital', 'none'].includes(q.works[id].state)) return null;
  const bad = pages?.seem_bad ?? [], going = check?.state === 'waiting' || check?.state === 'working';
  const some = check && (check.bad > 0 || check.fair > 0 || check.left_out > 0);
  return (
    <section>
      {listed && bad.length > 0 && (
        <>
          <p className="text-xs text-muted">{check?.state === 'done' ? tr`Nestas páginas, o texto não corresponde à imagem, ou nem deu para comparar:` : tr`Quase nenhuma palavra destas páginas aparece no resto do livro, como acontece em quadros impressos de lado. Olhe-as na imagem:`}</p>
          <ul className="flex flex-wrap gap-x-3 text-xs mt-1">
            {bad.slice(0, MANY).map((p) => <li key={p.page_num}><a className="link" href={href('leitor', id, { p: p.page_num })}>{pageLabel(p)}</a></li>)}
            {bad.length > MANY && <li className="text-muted">{tr`e mais ${bad.length - MANY}`}</li>}
          </ul>
        </>
      )}
      {check && going && (
        <div className="text-xs text-muted mt-2" role="status">
          {check.pages > 0 && <progress className="w-full accent-accent" max={check.pages} value={check.done} aria-label={tr`Páginas verificadas`} />}
          <p>
            {check.pages > 0 && tr`${check.done} de ${check.pages} páginas.`}{' '}
            {check.paused ? tr`Em pausa: o que já foi verificado fica guardado.` : check.held ? tr`Esperando terminar o texto que está sendo refeito.` : check.state === 'waiting' ? tr`Na fila: uma obra é verificada por vez.`
              : check.seconds_left != null && tr`Faltam cerca de ${tr`${Math.max(1, Math.round(check.seconds_left / 60))} min`}.`}
          </p>
        </div>
      )}
      {check?.state === 'done' && (
        <p className="text-xs text-muted mt-2">
          {tr`As ${check.pages.toLocaleString(LOCALE)} páginas foram comparadas com a imagem.`}{' '}
          {some ? [
            check.bad > 0 && times(check.bad, tr`tem o texto ruim`, tr`têm o texto ruim`), check.fair > 0 && times(check.fair, tr`tem o texto irregular`, tr`têm o texto irregular`),
            check.left_out > 0 && times(check.left_out, tr`não pôde ser medida`, tr`não puderam ser medidas`),
          ].filter(Boolean).join(', ') + '.' : tr`Todas têm o texto bom.`}
        </p>
      )}
      {check?.state === 'failed' && <p className="text-xs text-bad mt-2">{check.problem} <span className="text-muted">{tr`O que já foi verificado está guardado, e dá para continuar de onde parou.`}</span></p>}
      <ErrorNote>{error}</ErrorNote>
      <div className="flex flex-wrap items-center gap-2 mt-2">
        {going ? <button className="btn" disabled={busy} onClick={() => run(async () => known.set(await api.pausePages(id, !check.paused)))}>{check.paused ? tr`Continuar` : tr`Pausar`}</button>
          : <button className="btn" disabled={busy || !!q.problem} title={tr`Relê todas as páginas da imagem e compara com o texto do PDF. Leva alguns minutos, e nada muda na obra.`} onClick={() => run(async () => known.set(await api.checkPages(id)))}>
            {check?.state === 'done' ? tr`Verificar todas de novo` : check?.state === 'failed' ? tr`Continuar a verificação` : tr`Verificar todas as páginas`}
          </button>}
        {listed && (bad.length > 0 || !!check?.done) && <a className="link text-xs" href={href('biblioteca', 'paginas', { obra: id })}>{tr`Ver ao lado da imagem`}</a>}
      </div>
    </section>
  );
}

/** Of the panel of a work, inside the part about its text, which says in its title how good it is (`faultOf`). */
export function QualityOf({ id, known }: { id: number; known: Known }) {
  const { busy, error, run } = useAction();
  const q = known.data, work = q?.works[id];
  const measuring = !!q?.queued_works.includes(id);
  if (!isMeasured(known, id)) return null;
  const state = work?.state;
  return (
    <section>
      {state === 'digital' && <p className="text-xs text-muted">{tr`Este PDF nasceu com texto, e não de um livro digitalizado. Não há imagem das páginas para comparar, nem para ler de novo.`}</p>}
      {state === 'good' && <p className="text-xs text-muted">{tr`Das palavras das páginas medidas, ${percent(work!.score!)} batem com a imagem.`}</p>}
      {state && isFaulty(state) && (
        <>
          <p className="text-xs text-muted">{MEANING[state as Faulty]}</p>
          {state !== 'none' && <p className="text-xs mt-1">{work!.notes == null ? tr`Das palavras das páginas medidas, ${percent(work!.score!)} batem com a imagem.` : tr`Das palavras das páginas medidas, ${percent(work!.score!)} batem com a imagem; nas páginas de notas, ${percent(work!.notes)}.`}</p>}
          <ul className="flex flex-wrap gap-x-3 text-xs text-muted mt-1">
            {state !== 'none' && work!.pages.map((p) => <li key={p.page_num}><a className="link" href={href('leitor', id, { p: p.page_num })}>{pageLabel(p)}</a>: {percent(p.score)}{p.notes && tr`, página de notas`}</li>)}
          </ul>
        </>
      )}
      {!!work?.problem && !measuring && <p className="text-xs text-muted">{tr`Não consegui medir:`} {work.problem}</p>}
      <ErrorNote>{error}</ErrorNote>
      {measuring ? <p className="text-xs text-muted mt-2" role="status">{tr`Comparando com as imagens…`}</p>
        : state !== 'digital' && <button className="btn mt-2" disabled={busy} title={tr`Relê cinco páginas da imagem e compara com o texto do PDF. Nada muda na obra.`} onClick={() => run(async () => known.set(await api.measureText(id)))}>{tr`Medir de novo`}</button>}
    </section>
  );
}

/** What was found of an item of Zotero before it is imported, when the user asked. */
export function QualityOfItem({ item, known }: { item: string; known: Known }) {
  const q = known.data, found = q?.items[item];
  if (q?.queue.includes(item)) return <span className="block text-xs text-muted mt-0.5" role="status">{tr`Comparando com as imagens…`}</span>;
  if (!found) return null;
  if (!found.state) return <span className="block text-xs text-muted mt-0.5">{tr`Não consegui medir:`} {found.problem}</span>;
  return (
    <span className={`block text-xs mt-0.5 ${isFaulty(found.state) ? 'text-bad' : 'text-muted'}`}>
      <span className="inline-block first-letter:uppercase">{NAMES[found.state]}</span>
      {found.score != null && <> · {tr`${percent(found.score)} das palavras batem com a imagem`}{found.notes != null && tr`, ${percent(found.notes)} nas notas`}</>}
    </span>
  );
}
