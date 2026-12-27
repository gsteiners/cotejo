import { useMemo, useState } from 'react';
import { api } from '../api';
import { Chip, find } from '../codes/shared';
import { useShared } from '../App';
import { tr } from '../lang';
import { CropPicture } from '../reader/CropPicture';
import type { ObsidianMark, ObsidianPlace, ObsidianWritten } from '../types';
import { Dialog, ErrorNote, Loading, useAction, useData } from '../ui';

/**
 * The note of a work in the user's Obsidian (`services/obsidian.py`): which highlights go in it, how many they are, and what would be lost
 * of what was changed inside it. Nothing is written until the button is pressed. `extra` are highlights chosen elsewhere, which go too.
 */
export function ObsidianDialog({ work, extra = [], onClose }: { work: number; extra?: number[]; onClose: () => void }) {
  const { data, error: failed, reload } = useData(() => api.obsidianNote(work), [work]);
  const { codes } = useShared();
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [withNote, setWithNote] = useState<boolean | null>(null);
  const [all, setAll] = useState(false);
  const [done, setDone] = useState<ObsidianWritten | null>(null);
  const { busy, error, run } = useAction();
  const more = useMemo(() => new Set(extra), [extra]);
  if (!data) return <Dialog title={tr`Nota no Obsidian`} onClose={onClose}><Loading error={failed} /></Dialog>;

  const isIn = (m: ObsidianMark) => touched[m.zotero_key] ?? (m.chosen || more.has(m.id));
  const chosen = data.marks.filter(isIn);
  // A highlight stays in the list when its mark is taken off, so that it can be put back.
  const listed = data.marks.filter((m) => all || m.usual || m.there || more.has(m.id) || m.zotero_key in touched);
  const others = data.marks.length - listed.length;
  const entering = chosen.filter((m) => !m.there).length, leaving = data.marks.filter((m) => m.there && !isIn(m)).length + data.gone;
  const crops = chosen.some((m) => m.area);
  const inside = chosen.filter((m) => m.embedded).length;
  const note = data.reading_note && (withNote ?? data.with_note);
  const set = (marks: ObsidianMark[], on: boolean) => { setDone(null); setTouched({ ...touched, ...Object.fromEntries(marks.map((m) => [m.zotero_key, on])) }); };
  const write = (over = '') => run(async () => {
    setDone(null);
    const answer = await api.writeObsidianNote(work, { keys: chosen.map((m) => m.zotero_key), reading_note: note, over });
    if (!answer.ask) await reload();
    setDone(answer);
  });
  const open = (where: { url: string }) => <a className="link" href={where.url}>{tr`Abrir no Obsidian`}</a>;

  return (
    <Dialog title={tr`Nota no Obsidian`} onClose={onClose} wide>
      <p className="break-words">{data.note ? <>{tr`Esta obra já tem uma nota:`} <strong>{data.note.name}</strong> · {open(data.note)}</> : tr`Cria uma nota para esta obra em “${data.folder}”.`}</p>
      <p className="text-xs text-muted mt-1">{tr`O Cotejo só escreve entre as duas marcas que põe na nota. O que você escreve antes ou depois delas fica como está. As propriedades do começo são escritas uma vez só, e depois são suas.`}</p>
      {data.others.length > 0 && <p className="text-xs mt-2">{tr`Há outra nota com as marcas desta obra, que não é atualizada:`} {data.others.join('; ')}</p>}

      {data.marks.length ? (
        <>
          <div className="flex flex-wrap gap-2 items-center mt-4 mb-2">
            <p className="flex-1" role="status">
              <strong>{chosen.length === 1 ? tr`1 trecho` : tr`${chosen.length} trechos`}</strong>
              {data.note && (entering > 0 || leaving > 0) && <span className="text-muted">{': '}{[entering > 0 && (entering === 1 ? tr`1 entra` : tr`${entering} entram`), leaving > 0 && (leaving === 1 ? tr`1 sai` : tr`${leaving} saem`)].filter(Boolean).join(', ')}</span>}
            </p>
            {listed.length > 0 && <button className="btn" onClick={() => set(listed, !chosen.length)}>{chosen.length ? tr`Desmarcar todos` : tr`Marcar todos`}</button>}
            {(others > 0 || all) && <button className="btn" aria-pressed={all} onClick={() => setAll(!all)}>{all ? tr`Só os escolhidos` : tr`Ver os outros (${others})`}</button>}
          </div>
          <p className="text-xs text-muted mb-2">{tr`Vêm marcados os essenciais e os que têm código ou comentário. Os antigos que faltam rever e os que estão dentro do PDF ficam de fora.`}</p>
          <div className="max-h-[42vh] overflow-y-auto border-y border-line">
            {listed.map((m) => (
              <label key={m.zotero_key} className="flex gap-3 py-2 pr-2 border-b border-line last:border-0" style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 64px' }}>
                <input type="checkbox" className="mt-1" checked={isIn(m)} onChange={(e) => set([m], e.target.checked)} />
                <span className="flex-1 min-w-0 border-l-4 pl-2.5" style={{ borderColor: m.color || 'var(--color-line)' }}>
                  <span className="flex gap-2 text-xs text-muted">
                    <span className="flex-1">{[m.essential && tr`★ essencial`, m.review === 'todo' && tr`a rever`, m.embedded && tr`dentro do PDF`, data.note && !m.there && isIn(m) && tr`novo na nota`].filter(Boolean).join(' · ')}</span>
                    <span className="whitespace-nowrap">{m.page}</span>
                  </span>
                  {m.area && <CropPicture id={m.id} area={m.area} width={300} className="max-h-24 mt-1" />}
                  {m.text && <span className="line-clamp-2">{m.text}</span>}
                  {m.comment && <span className="text-xs mt-1 text-accent line-clamp-2">{m.comment}</span>}
                  {m.codes.length > 0 && <span className="flex flex-wrap gap-1 mt-1">{m.codes.map((c) => <Chip key={c} path={c} code={find(codes, c.toLowerCase())} />)}</span>}
                </span>
              </label>
            ))}
            {!listed.length && <p className="text-muted py-3">{tr`Nenhum destaque desta obra é essencial, nem tem código ou comentário.`}</p>}
          </div>
        </>
      ) : <p className="text-muted mt-4">{tr`Esta obra não tem destaques. A nota leva só a referência.`}</p>}

      {data.reading_note && <label className="flex gap-2 mt-3"><input type="checkbox" checked={note} onChange={(e) => { setDone(null); setWithNote(e.target.checked); }} />
        <span>{tr`Levar uma cópia da nota de leitura`}<span className="block text-xs text-muted">{tr`Continue a escrevê-la no Zotero ou no Leitor: a cópia é trocada a cada atualização.`}</span></span></label>}
      {inside > 0 && <p className="text-xs mt-3">{tr`Há trechos de dentro do PDF. Quando as anotações do PDF forem importadas no Zotero, os links deles passam a abrir só a página.`}</p>}
      {crops && <p className="text-xs mt-3">{tr`As imagens dos recortes vão para a pasta “recortes”, junto das notas.`}</p>}
      <ErrorNote>{error}</ErrorNote>
      {done?.ask ? (
        <div className="border border-line rounded px-3 py-2 mt-4" role="alert">
          <p>{tr`Alguém mudou a nota entre as marcas do Cotejo. Se você gravar, estas linhas se perdem:`}</p>
          <pre className="text-xs whitespace-pre-wrap break-words max-h-40 overflow-y-auto my-2">{done.ask.lost.join('\n')}</pre>
          <p className="text-xs text-muted mb-3">{tr`Para guardar alguma, leve-a no Obsidian para antes ou depois das marcas.`}</p>
          <div className="flex gap-2 items-center"><button className="btn btn-danger" disabled={busy} onClick={() => write(done.ask!.seen)}>{busy ? tr`Gravando…` : tr`Gravar por cima`}</button><button className="btn" onClick={() => setDone(null)}>{tr`Deixar como está`}</button>{open(done.note)}</div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-3 items-center mt-4">
          <button data-first className="btn btn-primary" disabled={busy} onClick={() => write()}>{busy ? tr`Gravando…` : data.note ? (chosen.length === 1 ? tr`Atualizar a nota com 1 trecho` : tr`Atualizar a nota com ${chosen.length} trechos`) : chosen.length === 1 ? tr`Criar a nota com 1 trecho` : tr`Criar a nota com ${chosen.length} trechos`}</button>
          <span role="status">{done && <>{done.wrote ? tr`Nota gravada.` : tr`A nota já estava em dia: nada mudou.`} {open(done.note)}</>}</span>
        </div>
      )}
      {done && done.left.length > 0 && <p className="text-xs mt-3">{tr`Estas imagens saíram da nota e continuam no cofre, pois você pode tê-las usado em outro lugar. Se não, apague-as no Obsidian:`} <Places of={done.left} /></p>}
      {done && done.kept.length > 0 && <p className="text-xs mt-3">{tr`Estas imagens foram mudadas ou movidas por você e ficam como estão. Para eu desenhar de novo uma delas, apague-a no Obsidian:`} <Places of={done.kept} /></p>}
      {done && done.missing > 0 && <p className="text-xs mt-3">{tr`Recortes que foram sem a imagem, porque não consegui abrir o PDF: ${done.missing}`}</p>}
    </Dialog>
  );
}

const Places = ({ of }: { of: ObsidianPlace[] }) => <>{of.map((p, n) => <span key={p.url}>{n > 0 && ', '}<a className="link" href={p.url}>{p.name}</a></span>)}</>;
