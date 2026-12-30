import { useEffect } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { tr } from '../lang';
import { href } from '../route';
import { TextQuality, TextState, pageLabel } from '../types';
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

const percent = (part: number) => `${Math.round(part * 100)}%`;

export const isFaulty = (state?: TextState | '') => FAULTY.includes(state as Faulty);

/** What the list of works says of one, only when there is something to know. */
export const faultOf = (work?: TextQuality) => isFaulty(work?.state) && NAMES[work!.state as Faulty];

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

/** The part of the library about it: in how many works there is something wrong, and what is still being measured. */
export function Qualities({ known, shown, onShow }: { known: Known; shown: boolean; onShow: (on: boolean) => void }) {
  const { data: q, error } = known;
  const faulty = Object.values(q?.works ?? {}).filter((w) => isFaulty(w.state)).length;
  if (!error && (!q || !(q.on || q.waiting || Object.keys(q.works).length))) return null;
  return (
    <>
      <h2 className="font-semibold mt-6 mb-1">{tr`Texto dos PDFs`}</h2>
      <ErrorNote>{error}</ErrorNote>
      {(faulty > 0 || shown) && <button className="link text-left block" aria-pressed={shown} onClick={() => onShow(!shown)}>{faulty === 1 ? tr`1 obra com texto ruim ou irregular` : tr`${faulty} obras com texto ruim ou irregular`}</button>}
      {q && (q.problem ? <p className="text-xs text-muted">{tr`Não dá para saber quais têm um texto ruim.`} {q.problem} <Settings /></p>
        : q.waiting ? <p className="text-xs text-muted mt-1" role="status">{q.measuring ? tr`Comparando com as imagens: ${q.measuring}.` : tr`Comparando com as imagens.`} {q.waiting === 1 ? tr`Falta 1.` : tr`Faltam ${q.waiting}.`}</p>
        : !faulty && <p className="text-xs text-muted">{tr`Nenhum dos medidos tem o texto ruim.`}</p>)}
    </>
  );
}

/** Whether there is something to say of the text of a work: nothing is said of a good one. */
export const isMeasured = (known: Known, id: number) => !!known.data && (known.data.queued_works.includes(id) || !!known.data.works[id]?.problem || isFaulty(known.data.works[id]?.state));

/** Of the panel of a work, inside the part about its text, which says in its title how good it is (`faultOf`). */
export function QualityOf({ id, known }: { id: number; known: Known }) {
  const { busy, error, run } = useAction();
  const q = known.data, work = q?.works[id];
  const measuring = !!q?.queued_works.includes(id);
  if (!isMeasured(known, id)) return null;
  const state = work?.state as Faulty | '' | undefined;
  return (
    <section>
      {state && isFaulty(state) && (
        <>
          <p className="text-xs text-muted">{MEANING[state]}</p>
          {state !== 'none' && <p className="text-xs mt-1">{work!.notes == null ? tr`Das palavras das páginas medidas, ${percent(work!.score!)} batem com a imagem.` : tr`Das palavras das páginas medidas, ${percent(work!.score!)} batem com a imagem; nas páginas de notas, ${percent(work!.notes)}.`}</p>}
          <ul className="flex flex-wrap gap-x-3 text-xs text-muted mt-1">
            {state !== 'none' && work!.pages.map((p) => <li key={p.page_num}><a className="link" href={href('leitor', id, { p: p.page_num })}>{pageLabel(p)}</a>: {percent(p.score)}{p.notes && tr`, página de notas`}</li>)}
          </ul>
        </>
      )}
      {!!work?.problem && !measuring && <p className="text-xs text-muted">{tr`Não consegui medir:`} {work.problem}</p>}
      <ErrorNote>{error}</ErrorNote>
      {measuring ? <p className="text-xs text-muted mt-2" role="status">{tr`Comparando com as imagens…`}</p>
        : <button className="btn mt-2" disabled={busy} title={tr`Relê cinco páginas da imagem e compara com o texto do PDF. Nada muda na obra.`} onClick={() => run(async () => known.set(await api.measureText(id)))}>{tr`Medir de novo`}</button>}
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
