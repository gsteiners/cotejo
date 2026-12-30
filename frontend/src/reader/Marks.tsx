import { DragEvent, ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { CodeChoice } from '../codes/CodeChoice';
import { useCodeDrop } from '../codes/drop';
import { Chip, above, find, hasCodes, isCode, isEssential, keyOf, keysOf, pathOf } from '../codes/shared';
import { IconButton, Picture } from '../icons';
import { tr } from '../lang';
import { href } from '../route';
import { HIGHLIGHT_COLORS, HIGHLIGHT_KINDS, Highlight, JoinGroup, StaleTexts, WorkDetail } from '../types';
import { Dialog, ErrorNote, Loading, useData } from '../ui';
import { CaptionedFigures, ofMark } from './Captioned';
import { CropPicture } from './CropPicture';
import { onText, placeLabel } from './HighlightPanel';
import { redone } from './Texts';

/** Back from an item, the list is at it, wherever it was chosen; as the pages go by, it goes along. */
export function useFollowing(items: { id: number; page_num: number }[], page: number, lastSeen: number) {
  const list = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  useEffect(() => {
    if (!list.current) return; // a work without highlights shows no list
    const id = first.current && items.some((i) => i.id === lastSeen) ? lastSeen : items.find((i) => i.page_num >= page)?.id;
    const item = list.current.querySelector<HTMLElement>(`[data-id="${id}"]`);
    first.current = false;
    if (!item) return;
    // The rows that were never on the screen have a guessed height, and the item moves as they get their own.
    let frame = 0;
    const put = (again: number) => {
      if (!list.current) return;
      list.current.scrollTop = item.offsetTop - list.current.offsetTop;
      if (again) frame = requestAnimationFrame(() => put(again - 1));
    };
    put(4);
    return () => cancelAnimationFrame(frame);
  }, [page]);
  return list;
}

/**
 * Those of any of the `colors`, or of all with none chosen, and, by code, those with some of `codes` (all, with `every`) or, with none chosen, what `coded` says.
 * `review` is where they stand for who goes over the old ones, `essential` leaves only the essential ones, and `drawn` those that are in a drawing of the vault, or in none.
 */
export interface MarkFilter { colors: string[]; coded: string; codes: string[]; every: boolean; review: Highlight['review']; essential: boolean; drawn: '' | 'yes' | 'no' }
/** Values of `coded`. They cannot be codes, as nothing comes before the colon. */
export const NO_CODE = ':none', ANY_CODE = ':any';
export const ALL_MARKS: MarkFilter = { colors: [], coded: '', codes: [], every: false, review: '', essential: false, drawn: '' };
export const WITHOUT_CODE: MarkFilter = { ...ALL_MARKS, coded: NO_CODE };
export const TO_REVIEW: MarkFilter = { ...ALL_MARKS, review: 'todo' };
/** `inDrawings` has the keys of those that are in one. */
export const passes = (h: Highlight, { colors, coded, codes, every, review, essential, drawn }: MarkFilter, inDrawings?: Set<string>) => {
  if (colors.length && !colors.includes(h.color)) return false;
  if ((review && h.review !== review) || (essential && !h.tags.some(isEssential))) return false;
  if (drawn && inDrawings && inDrawings.has(h.zotero_key) !== (drawn === 'yes')) return false;
  const keys = keysOf(h);
  if (codes.length) return hasCodes(keys, codes, every);
  return coded === NO_CODE ? !keys.length && !h.embedded : coded === ANY_CODE ? !!keys.length : true;
};

/** The codes in these highlights and those they are under, in the order of the tree, with how many highlights each stands for. */
function codesOf(highlights: Highlight[]) {
  const counts = new Map<string, number>();
  const paths = new Map<string, string>();
  for (const h of highlights) {
    const here = h.tags.filter(isCode).map(pathOf).flatMap((p) => [...above(p), p]);
    for (const p of here) if (!paths.has(p.toLowerCase())) paths.set(p.toLowerCase(), p);
    for (const k of new Set(here.map((p) => p.toLowerCase()))) counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  const inOrder = (a: string[], b: string[]) => {
    const at = a.findIndex((part, i) => part !== b[i]);
    return at < 0 ? a.length - b.length : at >= b.length ? 1 : a[at].localeCompare(b[at], 'pt', { numeric: true });
  };
  return [...counts].map(([key, n]) => ({ key, path: paths.get(key)!, n, parts: key.split('/') })).sort((a, b) => inOrder(a.parts, b.parts));
}

/** The user's highlights in a work: filtered, chosen one by one or many, and coded together. */
export function HighlightList({ work, all, marks, latest, drawn, doc, page, q, onQuery, filter, onFilter, picked, onPicked, busy, texts, onTexts, onCode, onDropCode, onSequence, onReview, onEssential, onKeep, onDelete, onJoin, onCards, onBoard, onLift, onObsidian, children }: {
  work: WorkDetail;
  all: Highlight[];
  /** Those that pass the filters. */
  marks: Highlight[];
  /** The one selected last. */
  latest: number;
  /** The keys of those that are in a drawing of the user's vault. */
  drawn: Set<string>;
  doc?: number;
  page: number;
  q: string;
  onQuery: (q: string) => void;
  filter: MarkFilter;
  onFilter: (f: MarkFilter) => void;
  picked: Set<number>;
  onPicked: (ids: Set<number>) => void;
  busy: boolean;
  /** Those whose text is not that of the PDF; null while nobody looked. */
  texts: StaleTexts | null;
  /** Shows them, to bring them up to date. */
  onTexts: () => void;
  onCode: (ids: number[]) => void;
  /** Codes dragged from the window of codes were dropped on a highlight. */
  onDropCode: (id: number, paths: string[]) => void;
  onSequence: () => void;
  /** Goes over the old ones, one at a time. */
  onReview: () => void;
  onEssential: (ids: number[]) => void;
  /** Leaves old ones as they are or, if not, has them gone over. */
  onKeep: (ids: number[], kept: boolean) => void;
  onDelete: (ids: number[]) => void;
  /** With some highlights, to make one of them; without, to see the suggestions. */
  onJoin: (ids?: number[]) => void;
  onCards: (ids: number[]) => void;
  /** Puts them in the board beside the page, or begins to drag them there; absent when there is none. */
  onBoard?: (ids: number[]) => void;
  onLift?: (e: DragEvent, ids: number[]) => void;
  /** To the note of the work in Obsidian; not there without a folder for the notes. */
  onObsidian?: (ids: number[]) => void;
  children: ReactNode;
}) {
  const { codes } = useShared();
  const list = useFollowing(marks.filter((h) => h.document_id === doc), page, latest);
  // One that was chosen stays there when no highlight has it any more, or it could not be taken off.
  const colors = useMemo(() => [...new Set([...all.map((h) => h.color), ...filter.colors].filter(Boolean))], [all, filter.colors]);
  const used = useMemo(() => codesOf(all), [all]);
  const without = useMemo(() => all.filter((h) => passes(h, WITHOUT_CODE)).length, [all]);
  const waiting = marks.filter((h) => !h.embedded && !h.kept && !keysOf(h).length).length;
  const narrowed = !!(q.trim() || filter.colors.length || filter.coded || filter.codes.length || filter.review || filter.essential || filter.drawn);
  const standing = useMemo(() => { const n = { new: 0, todo: 0, done: 0, inside: 0 }; for (const h of all) if (h.review) n[h.review]++; return n; }, [all]);
  const essential = useMemo(() => all.filter((h) => h.tags.some(isEssential)).length, [all]);
  const inDrawings = useMemo(() => all.filter((h) => drawn.has(h.zotero_key)).length, [all, drawn]);
  const chosen = picked.size ? marks.filter((h) => picked.has(h.id)) : [];
  const free = (hs: Highlight[]) => hs.filter((h) => !h.embedded).map((h) => h.id);
  const [codeOver, codeDrop] = useCodeDrop((e) => {
    const id = Number((e.target as HTMLElement).closest<HTMLElement>('[data-id]')?.dataset.id);
    return marks.some((h) => h.id === id && !h.embedded) ? id : null;
  }, onDropCode);
  const last = useRef(-1);
  const toggle = (i: number, on: boolean, range: boolean) => {
    const next = new Set(picked);
    const from = range && last.current >= 0 ? last.current : i;
    for (const h of marks.slice(Math.min(from, i), Math.max(from, i) + 1)) if (!h.embedded) (on ? next.add(h.id) : next.delete(h.id));
    last.current = i;
    onPicked(next);
  };
  if (!all.length) return <div className="overflow-y-auto flex-1">{children}</div>;
  return (
    <>
      <div className="px-3 py-2 border-b border-line space-y-2">
        <div className="flex flex-wrap gap-2 items-center">
          <input className="input flex-1 min-w-32" type="search" value={q} onChange={(e) => onQuery(e.target.value)} placeholder={tr`Filtrar pelo texto`} aria-label={tr`Filtrar os destaques pelo texto`} />
          <CodeChoice className="flex-1 min-w-32" options={used} first={{ '': tr`Com e sem código`, [NO_CODE]: tr`Sem código (${without})`, [ANY_CODE]: tr`Com código` }}
            special={filter.coded} codes={filter.codes} every={filter.every} onChange={(codes, every, coded) => onFilter({ ...filter, codes, every, coded })} />
        </div>
        {(standing.todo + standing.done + standing.inside > 0 || filter.review || essential > 0 || filter.essential) && (
          <div className="flex flex-wrap gap-2 items-center">
            {(standing.todo + standing.done + standing.inside > 0 || filter.review) && (
              <select className="input flex-1 min-w-32" aria-label={tr`Novos ou antigos`} value={filter.review} onChange={(e) => onFilter({ ...filter, review: e.target.value as MarkFilter['review'] })}>
                <option value="">{tr`Novos e antigos`}</option>
                <option value="new">{tr`Novos (${standing.new})`}</option>
                <option value="todo">{tr`A rever (${standing.todo})`}</option>
                <option value="done">{tr`Antigos já revistos (${standing.done})`}</option>
                {(standing.inside > 0 || filter.review === 'inside') && <option value="inside">{tr`Dentro do PDF (${standing.inside})`}</option>}
              </select>
            )}
            {(essential > 0 || filter.essential) && <IconButton picture="star" full={filter.essential} name={tr`Só essenciais (${essential})`} pressed={filter.essential} onClick={() => onFilter({ ...filter, essential: !filter.essential })}>{essential}</IconButton>}
          </div>
        )}
        {(inDrawings > 0 || filter.drawn) && (
          <select className="input w-full" aria-label={tr`Esquemas do Obsidian`} value={filter.drawn} onChange={(e) => onFilter({ ...filter, drawn: e.target.value as MarkFilter['drawn'] })}>
            <option value="">{tr`Em esquemas ou não`}</option>
            <option value="yes">{tr`Já está em um esquema (${inDrawings})`}</option>
            <option value="no">{tr`Ainda não está em um esquema (${all.length - inDrawings})`}</option>
          </select>
        )}
        {filter.review === 'inside' && <p className="text-xs text-muted">{tr`Estes foram feitos em outro programa, e só podem ser revistos depois que você importar as anotações do arquivo no Zotero e sincronizar. Lá eles ganham outra chave: um cartão ou um link feito antes passa a abrir só a página.`}</p>}
        {(colors.length > 1 || filter.colors.length > 0) && (
          <div className="flex flex-wrap gap-1.5 items-center" role="group" aria-label={tr`Cores`}>
            {colors.map((c) => {
              const on = filter.colors.includes(c);
              return (
                <button key={c} className={`w-4 h-4 rounded-sm ${on ? 'ring-2 ring-strong' : filter.colors.length ? 'opacity-50' : ''}`} style={{ background: c }} aria-label={HIGHLIGHT_COLORS[c] ?? tr`Cor ${c}`} aria-pressed={on}
                  title={`${HIGHLIGHT_COLORS[c] ?? c} (${all.filter((h) => h.color === c).length}): ${on ? tr`tirar do filtro` : filter.colors.length ? tr`somar às escolhidas` : tr`só esta cor`}`}
                  onClick={() => onFilter({ ...filter, colors: on ? filter.colors.filter((x) => x !== c) : [...filter.colors, c] })} />
              );
            })}
            {filter.colors.length > 0 && <button className="link text-xs ml-1" onClick={() => onFilter({ ...filter, colors: [] })}>{tr`Todas as cores`}</button>}
          </div>
        )}
        {!chosen.length && !!texts?.changed.length && (redone(texts) ? (
          <div className="border border-line rounded px-3 py-2 text-xs space-y-2">
            <p>{redone(texts) === 1 ? tr`O texto de 1 destaque não é mais o do PDF.` : tr`O texto de ${redone(texts)} destaques não é mais o do PDF.`}</p>
            <button className="btn" disabled={busy} onClick={onTexts}>{tr`Atualizar o texto dos destaques…`}</button>
          </div>
        ) : (
          <button className="link text-xs block" disabled={busy} onClick={onTexts} title={tr`Destaques em que o texto guardado e o do PDF não são iguais, em geral por espaços, hífens ou números de nota`}>{tr`Atualizar o texto dos destaques (${texts.changed.length})…`}</button>
        ))}
        <div className="flex flex-wrap gap-1.5 items-center">
          {chosen.length ? (
            <>
              <button className="btn btn-icon btn-primary" disabled={busy} onClick={() => onCode(chosen.map((h) => h.id))} title={tr`Tecla E`}><Picture name="code" />{tr`Codificar ${chosen.length === 1 ? tr`o marcado` : tr`os ${chosen.length} marcados`}`}</button>
              {chosen.length > 1 && chosen.every((h) => h.document_id === chosen[0].document_id) && <IconButton picture="join" name={tr`Juntar`} hint={tr`Os marcados viram um destaque só`} disabled={busy} onClick={() => onJoin(chosen.map((h) => h.id))} />}
              {onBoard && <IconButton picture="board" name={tr`Pôr no quadro`} hint={tr`Como cartões, no quadro ao lado (tecla Q). Também dá para arrastar os marcados até o lugar`} disabled={busy} onClick={() => onBoard(chosen.map((h) => h.id))} />}
              <IconButton picture="card" name={tr`Copiar como cartão`} hint={tr`Para colar no Excalidraw, com links para voltar ao trecho (tecla Q)`} onClick={() => onCards(chosen.map((h) => h.id))} />
              {onObsidian && <IconButton picture="obsidian" name={tr`Nota no Obsidian…`} hint={tr`Leva os marcados para a nota desta obra no Obsidian`} onClick={() => onObsidian(chosen.map((h) => h.id))} />}
              <IconButton picture="star" full={chosen.every((h) => h.tags.some(isEssential))} name={chosen.every((h) => h.tags.some(isEssential)) ? tr`Tirar de essenciais` : tr`Marcar como essenciais`} hint={tr`Marca como essenciais ou, se todos já são, tira a marca (tecla S)`} disabled={busy} onClick={() => onEssential(chosen.map((h) => h.id))} />
              {chosen.some((h) => h.review === 'todo') && <IconButton picture="keep" name={tr`Manter assim`} hint={tr`Os destaques antigos continuam valendo, como estão (tecla M)`} disabled={busy} onClick={() => onKeep(chosen.filter((h) => h.review === 'todo').map((h) => h.id), true)} />}
              {chosen.some((h) => h.review === 'new' || h.kept) && <IconButton picture="later" name={tr`Pôr a rever`} hint={tr`Põe estes destaques entre os antigos, para rever`} disabled={busy} onClick={() => onKeep(chosen.filter((h) => h.review === 'new' || h.kept).map((h) => h.id), false)} />}
              <IconButton picture="trash" className="btn-danger" name={tr`Excluir…`} hint={tr`Vão para a lixeira do Zotero (tecla X)`} disabled={busy} onClick={() => onDelete(chosen.map((h) => h.id))} />
              <IconButton picture="close" name={tr`Desmarcar`} className="ml-auto" onClick={() => onPicked(new Set())} />
            </>
          ) : (
            <>
              {standing.todo > 0 && <button className="btn btn-primary" onClick={onReview} title={tr`Um destaque antigo de cada vez, a partir desta página, para dizer o que fica`}>{tr`Rever em sequência (${standing.todo})`}</button>}
              <button className={`btn ${standing.todo ? '' : 'btn-primary'}`} disabled={!waiting} onClick={onSequence} title={tr`Um destaque sem código de cada vez, a partir desta página`}>{tr`Codificar em sequência ${waiting ? `(${waiting})` : ''}`}</button>
              {narrowed && free(marks).length > 0 && <button className="btn" disabled={busy} onClick={() => onCode(free(marks))} title={tr`Aplica um código a todos os que passam no filtro`}>{tr`Codificar todos (${free(marks).length})`}</button>}
              {narrowed && free(marks).length > 0 && <IconButton picture="all" name={tr`Marcar todos`} hint={tr`Marca todos os que passam no filtro, para agir em todos de uma vez`} onClick={() => onPicked(new Set(free(marks)))} />}
              <IconButton picture="join" name={tr`Juntar pedaços…`} hint={tr`Destaques partidos em vários, da mesma cor e um logo depois do outro`} onClick={() => onJoin()} />
              {onObsidian && <IconButton picture="obsidian" name={tr`Nota no Obsidian…`} hint={tr`Uma nota no seu cofre, com os destaques que você escolher`} onClick={() => onObsidian([])} />}
            </>
          )}
        </div>
      </div>
      <div ref={list} className="overflow-y-auto flex-1" {...codeDrop}>
        {children}
        {marks.map((h, i) => (
          <div key={h.id} data-id={h.id} className={`row flex border-b border-line rounded-none ${codeOver === h.id ? 'bg-accent/20 outline outline-1 -outline-offset-1 outline-accent' : ''}`} style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 64px' }}>
            <label className="pl-3 pt-3 pr-1">
              <input type="checkbox" className="block" disabled={!!h.embedded} checked={picked.has(h.id)} aria-label={tr`Marcar`} title={tr`Shift marca até aqui`} onChange={(e) => toggle(i, e.target.checked, (e.nativeEvent as MouseEvent).shiftKey)} />
            </label>
            <a className="block flex-1 min-w-0 pl-1 pr-3 py-2.5" href={href('leitor', work.id, { h: h.id })} onDragStart={onLift && ((e) => onLift(e, picked.has(h.id) ? chosen.map((x) => x.id) : [h.id]))}>
              <span className="block border-l-4 pl-2.5" style={{ borderColor: h.color || 'var(--color-line)' }}>
                <span className="flex gap-2 text-xs text-muted">
                  <span className="flex-1">{[h.tags.some(isEssential) && tr`★ essencial`, h.kind !== 'highlight' && HIGHLIGHT_KINDS[h.kind], h.review === 'todo' && tr`a rever`, drawn.has(h.zotero_key) && tr`em esquema`].filter(Boolean).join(' · ')}</span>
                  <span className="whitespace-nowrap">{placeLabel(h, work.documents.find((d) => d.id === h.document_id)!)}</span>
                </span>
                {h.area && <CropPicture id={h.id} area={h.area} width={300} className="max-h-32 mt-1" />}
                <CaptionedFigures {...ofMark(h)} plain className="max-h-32" />
                {h.text && <span className="block line-clamp-3">{h.text}</span>}
                {h.comment && <span className="block text-xs mt-1 text-accent line-clamp-2">{h.comment}</span>}
                {h.tags.some((t) => !isEssential(t)) && (
                  <span className="flex flex-wrap gap-1 mt-1.5">
                    {h.tags.filter((t) => !isEssential(t)).map((t) => (isCode(t) ? <Chip key={t} path={pathOf(t)} code={find(codes, keyOf(t))} /> : <span key={t} className="text-xs text-muted py-0.5">{t}</span>))}
                  </span>
                )}
              </span>
            </a>
          </div>
        ))}
      </div>
    </>
  );
}

const TABLET = tr`Se você destacou ou codificou no tablet, sincronize-o com o Zotero antes de juntar. Uma mudança feita lá, e ainda não enviada, num destaque que some na junção se perde.`;

/** Joins pieces of highlights: the ones given, or the ones the program found and the user accepts. */
export function JoinDialog({ work, given, page, doc, version, busy, error, onJoin, onClose }: {
  work: number;
  given: Highlight[] | null;
  page: number;
  doc?: number;
  version: unknown;
  busy: boolean;
  error: string;
  onJoin: (groups: number[][]) => void;
  onClose: () => void;
}) {
  const { data, error: failed } = useData<JoinGroup[]>(() => (given ? Promise.resolve([]) : api.joins(work)), [work, !given, version]);
  const [where, setWhere] = useState<'work' | 'page'>('work');
  const [which, setWhich] = useState<'cut' | 'all'>('cut');
  const [out, setOut] = useState<Set<number>>(new Set());
  if (given) return (
    <Dialog title={tr`Juntar estes destaques?`} onClose={onClose}>
      <Pieces pieces={given.map((h) => h.text)} color={given[0].color} />
      <p className="my-3">{tr`Fica um só, do começo do primeiro ao fim do último, com os códigos e os comentários de todos.`}</p>
      <p className="text-xs text-muted mb-4">{TABLET}</p>
      <ErrorNote>{error}</ErrorNote>
      <button data-first className="btn btn-primary" disabled={busy} onClick={() => onJoin([given.map((h) => h.id)])}>{busy ? tr`Juntando…` : tr`Juntar`}</button>
    </Dialog>
  );
  const here = (g: JoinGroup) => g.document_id === doc && g.page_num === page;
  const cut = (g: JoinGroup) => g.cut || which === 'all';
  const shown = (data ?? []).filter((g) => cut(g) && (where === 'work' || here(g)));
  const chosen = shown.filter((g) => !out.has(g.ids[0]));
  const count = (test: (g: JoinGroup) => boolean) => (data ?? []).filter(test).length;
  const toggle = (g: JoinGroup) => setOut((before) => { const next = new Set(before); if (!next.delete(g.ids[0])) next.add(g.ids[0]); return next; });
  return (
    <Dialog title={tr`Juntar pedaços de destaques`} onClose={onClose} wide>
      <p>{tr`Destaques da mesma cor, um logo depois do outro no mesmo parágrafo. Cada grupo aceito vira um destaque só, com os códigos e os comentários de todos.`}</p>
      <p className="border border-line rounded px-3 py-2 my-3 text-xs">{TABLET}</p>
      {!data ? <Loading error={failed} /> : !data.length ? <p className="text-muted">{tr`Não há pedaços para juntar nesta obra.`}</p> : (
        <>
          <div className="flex flex-wrap gap-2 items-center mb-2">
            <select className="input" aria-label={tr`Quais`} value={which} onChange={(e) => setWhich(e.target.value as typeof which)}>
              <option value="cut">{tr`Cortados no meio da frase (${count((g) => g.cut)})`}</option>
              <option value="all">{tr`Também frases inteiras em seguida (${count(() => true)})`}</option>
            </select>
            <select className="input" aria-label={tr`Onde`} value={where} onChange={(e) => setWhere(e.target.value as typeof where)}>
              <option value="work">{tr`Na obra toda (${count(cut)})`}</option>
              <option value="page">{tr`Só na página aberta (${count((g) => cut(g) && here(g))})`}</option>
            </select>
            <button className="btn" onClick={() => setOut(chosen.length ? new Set([...out, ...shown.map((g) => g.ids[0])]) : new Set())}>{chosen.length ? tr`Desmarcar todos` : tr`Marcar todos`}</button>
          </div>
          <div className="max-h-[50vh] overflow-y-auto border-y border-line">
            {shown.map((g) => (
              <label key={g.ids[0]} className="flex gap-3 py-2.5 border-b border-line last:border-0" style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 80px' }}>
                <input type="checkbox" className="mt-1.5" checked={!out.has(g.ids[0])} onChange={() => toggle(g)} />
                <Pieces pieces={g.pieces} color={g.color} />
              </label>
            ))}
            {!shown.length && <p className="text-muted py-3">{tr`Nada para juntar com essa escolha.`}</p>}
          </div>
          <ErrorNote>{error}</ErrorNote>
          <button className="btn btn-primary mt-4" disabled={busy || !chosen.length} onClick={() => onJoin(chosen.map((g) => g.ids))}>{busy ? tr`Juntando…` : tr`Juntar ${chosen.length === 1 ? tr`1 grupo` : tr`${chosen.length} grupos`}`}</button>
        </>
      )}
    </Dialog>
  );
}

/** Many highlights are only deleted after the user sees how many, and what goes with them. */
export function DeleteDialog({ marks, busy, error, onDelete, onClose }: { marks: Highlight[]; busy: boolean; error: string; onDelete: () => void; onClose: () => void }) {
  const count = (test: (h: Highlight) => boolean) => marks.filter(test).length;
  const [coded, commented, essential] = [count((h) => keysOf(h).length > 0), count((h) => !!h.comment.trim()), count((h) => h.tags.some(isEssential))];
  return (
    <Dialog title={marks.length === 1 ? tr`Excluir 1 destaque?` : tr`Excluir ${marks.length} destaques?`} onClose={onClose}>
      <p>{tr`Vão para a lixeira do Zotero, de onde ainda podem voltar. Aqui, uma vez só de Desfazer traz todos.`}</p>
      {coded + commented + essential > 0 && <p className="mt-3">{tr`Entre eles:`} {[coded && tr`${coded} com código`, commented && tr`${commented} com comentário`, essential && tr`${essential} essenciais`].filter(Boolean).join(', ')}.</p>}
      <ErrorNote>{error}</ErrorNote>
      <button data-first className="btn btn-danger mt-4" disabled={busy} onClick={onDelete}>{busy ? tr`Excluindo…` : tr`Excluir`}</button>
    </Dialog>
  );
}

const Pieces = ({ pieces, color }: { pieces: string[]; color: string }) => (
  <span className="quote block min-w-0 flex-1">
    {pieces.map((p, i) => <span key={i}>{i > 0 && ' '}<span className="rounded-sm" style={{ borderBottom: `2px solid ${color}` }}>{p}</span>{i < pieces.length - 1 && <span className="text-muted" aria-hidden> ┊</span>}</span>)}
  </span>
);
