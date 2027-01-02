import { useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { cut, times } from '../maps/shared';
import { Dissertation, GoalParagraph, GoalPlace } from '../types';
import { Loading, useData, useSettled } from '../ui';

// What is tied to a paragraph of the chapters, and what to do when the text changed: for the goals and for the through lines. How it is found again: services/anchors.py.

export type Tied = GoalParagraph;
/** What the list says of the place, and the sheet too. */
export const HOW: Record<GoalPlace['how'], string> = {
  here: tr`no lugar`, like: tr`o trecho foi reescrito`, lost: tr`o trecho mudou`, unread: tr`não consegui ler os capítulos`, off: tr`o arquivo está fora dos capítulos`,
};

export const Before = ({ text, label }: { text: string; label: string }) => <p className="text-xs text-muted mb-1.5"><strong className="font-medium">{label}:</strong> {cut(text, 260)}</p>;

/** Why a place is not for certain, and what the user may do. The sentences that name what is tied come from who uses it. */
export function Notice({ place: p, says, busy, onTie, onChoose, onLoose }: {
  place: GoalPlace; /** When the chapters cannot be read, and when nothing like it was found. */ says: { unread: string; lost: string }; busy: boolean; onTie: (p: Tied) => void; onChoose: () => void; /** Only where it may be of no passage. */ onLoose?: () => void;
}) {
  if (p.how === 'unread') return <p className="text-xs text-warn mt-1">{says.unread}</p>;
  if (p.how === 'off') return <p className="text-xs text-warn mt-1">{tr`O arquivo deste trecho está desmarcado em Pasta e capítulos.`}</p>;
  return (
    <div className="mt-2 text-xs">
      <p><strong className="text-warn">{p.how === 'like' ? tr`O trecho foi reescrito.` : tr`O trecho mudou.`}</strong> {p.how === 'like' ? tr`Este é o mais parecido com o de antes. É ele?` : says.lost}</p>
      {p.maybe.length > 0 && (
        <ul className="my-2">
          {p.maybe.map((m) => (
            <li key={`${m.chapter}\n${m.at}`} className="border-t border-line py-1.5 flex items-start gap-3">
              <span className="flex-1 min-w-0"><span className="text-muted">{tr`Seria este?`}</span> {cut(m.excerpt, 200)}{m.section && <span className="text-muted"> ({m.section})</span>}</span>
              <button className="btn" disabled={busy} onClick={() => onTie(m)}>{tr`É este`}</button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2 mt-2">
        {p.how === 'like' && <button className="btn" disabled={busy} onClick={() => onTie(p)}>{tr`É este`}</button>}
        <button className="btn" disabled={busy} onClick={onChoose}>{tr`Escolher outro lugar`}</button>
        {onLoose && <button className="btn" disabled={busy} onClick={onLoose}>{tr`Soltar do trecho`}</button>}
      </div>
    </div>
  );
}

/** The paragraphs of a chapter, or of all, to choose one by its words. */
export function Paragraphs({ d, chapter, onPick }: { d: Dissertation; chapter: string; onPick: (p: Tied) => void }) {
  const [q, setQ] = useState('');
  const asked = useSettled(q.trim(), 200);
  const { data, error } = useData(() => api.goalParagraphs(chapter, asked), [chapter, asked]);
  const names = new Map(d.chapters.map((c) => [c.key, c.name]));
  return (
    <div className="mt-2 border border-line rounded p-2">
      <input className="field" type="search" data-first value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && e.preventDefault()} placeholder={chapter ? tr`Palavras do trecho, neste capítulo` : tr`Palavras do trecho, em todos os capítulos`} aria-label={tr`Procurar o trecho`} />
      {!data ? <Loading error={error} /> : (
        <>
          <p className="text-xs text-muted my-1.5">{data.total > data.items.length ? tr`São ${data.total}; aparecem os ${data.items.length} primeiros. Escreva mais uma palavra.` : times(data.total, tr`trecho`, tr`trechos`)}</p>
          <ul className="max-h-64 overflow-y-auto">
            {data.items.map((p) => (
              <li key={`${p.chapter}\n${p.at}`} className="border-t border-line">
                <button type="button" className="row w-full text-left py-1.5 px-1 rounded-none text-xs" onClick={() => onPick(p)}>
                  <span className={p.heading ? 'font-semibold' : ''}>{cut(p.excerpt, 180)}</span>
                  {!chapter && <span className="block text-muted">{cut(names.get(p.chapter) ?? '', 70)}</span>}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
