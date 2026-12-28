import { useMemo, useState } from 'react';
import { tr } from '../lang';
import type { Highlight, StaleText, StaleTexts, WorkDetail } from '../types';
import { Dialog, ErrorNote } from '../ui';
import { placeLabel } from './HighlightPanel';

/** A text beside another, with what the other does not have marked. */
export const Differing = ({ parts }: { parts: [string, boolean][] }) => (parts.length ? <>{parts.map(([text, same], n) => <span key={n}>{n > 0 && ' '}{same ? text : <mark className="bg-[#5b3a1a] text-inherit rounded-sm px-0.5">{text}</mark>}</span>)}</> : <span className="text-muted">{tr`Nenhum texto`}</span>);

/** Those that say other words since the PDF was done again: the user is told of them, and not of a space or a hyphen, nor again of a text of theirs that they leave as it is. */
export const redone = (texts: StaleTexts | null) => (texts?.changed ?? []).filter((t) => !t.small && !t.doubt).length;

const WHY: Record<Exclude<StaleText['doubt'], ''>, string> = {
  edited: tr`Você mudou este texto no Zotero. Marque só se quiser trocá-lo pelo do PDF.`,
  unknown: tr`O texto deste PDF não foi refeito, e mesmo assim o do destaque é outro. Você pode tê-lo escrito à mão.`,
  length: tr`O tamanho é muito diferente. Veja se o texto novo é mesmo o do trecho.`,
};

/** Gives the highlights the text that the PDF has under them now, after the user sees both. */
export function TextsDialog({ work, texts, highlights, busy, error, onUpdate, onClose }: {
  work: WorkDetail;
  texts: StaleTexts;
  highlights: Highlight[];
  busy: boolean;
  error: string;
  onUpdate: (ids: number[]) => void;
  onClose: () => void;
}) {
  const words = texts.changed.filter((t) => !t.small);
  const [which, setWhich] = useState<'words' | 'all'>(words.length ? 'words' : 'all');
  /** What the user said of each. Of the others, only those with no doubt are to change. */
  const [said, setSaid] = useState<Map<number, boolean>>(new Map());
  const shown = which === 'words' ? words : texts.changed;
  const isOn = (t: StaleText) => said.get(t.id) ?? !t.doubt;
  const chosen = shown.filter(isOn);
  const mark = (some: StaleText[], on: boolean) => setSaid((before) => new Map([...before, ...some.map((t) => [t.id, on] as const)]));
  const byId = useMemo(() => new Map(highlights.map((h) => [h.id, h])), [highlights]);
  const label = (t: StaleText) => {
    const h = byId.get(t.id);
    const file = h && work.documents.find((d) => d.id === h.document_id);
    return h && file ? placeLabel(h, file) : '';
  };
  return (
    <Dialog title={tr`Atualizar o texto dos destaques`} onClose={onClose} wide>
      <p>{tr`Os marcados passam a dizer o que o PDF diz hoje no mesmo lugar. A posição, a cor, os comentários e os códigos não mudam, e uma vez só de Desfazer traz de volta todos os textos.`}</p>
      <p className="text-xs text-muted mt-2 mb-3">{tr`A nota do Obsidian muda na próxima vez que você a atualizar. Os cartões que já estão em um quadro ficam como estão.`}</p>
      {!shown.length ? <p className="text-muted">{tr`O texto de todos os destaques é o do PDF.`}</p> : (
        <>
          <div className="flex flex-wrap gap-2 items-center mb-2">
            {words.length > 0 && words.length < texts.changed.length && (
              <select className="input" aria-label={tr`Quais`} value={which} onChange={(e) => setWhich(e.target.value as typeof which)}>
                <option value="words">{tr`Com outras palavras (${words.length})`}</option>
                <option value="all">{tr`Também espaços, hífens, sinais e números de nota (${texts.changed.length})`}</option>
              </select>
            )}
            <button className="btn" onClick={() => mark(shown, !chosen.length)}>{chosen.length ? tr`Desmarcar todos` : tr`Marcar todos`}</button>
            <span className="text-xs text-muted" role="status">{tr`${chosen.length} de ${shown.length} marcados`}</span>
          </div>
          <div className="max-h-[50vh] overflow-y-auto border-y border-line">
            {shown.map((t) => (
              <label key={t.id} className="flex gap-3 py-2.5 border-b border-line last:border-0" style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 110px' }}>
                <input type="checkbox" className="mt-1 self-start" checked={isOn(t)} onChange={(e) => mark([t], e.target.checked)} />
                <span className="block min-w-0 flex-1 border-l-4 pl-2.5" style={{ borderColor: t.color || 'var(--color-line)' }}>
                  <span className="block text-xs text-muted">{label(t)}</span>
                  {t.doubt && <span className="block text-xs text-accent mt-0.5">{WHY[t.doubt]}</span>}
                  <span className="grid md:grid-cols-2 gap-x-4 gap-y-2 mt-1">
                    {([[tr`Antes`, t.was], [tr`Depois`, t.now]] as const).map(([name, parts]) => (
                      <span key={name} className="block min-w-0"><span className="label block">{name}</span><span className="quote block break-words"><Differing parts={parts} /></span></span>
                    ))}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <ErrorNote>{error}</ErrorNote>
          <button className="btn btn-primary mt-4" disabled={busy || !chosen.length} onClick={() => onUpdate(chosen.map((t) => t.id))}>
            {busy ? tr`Atualizando…` : chosen.length === 1 ? tr`Atualizar 1 destaque` : tr`Atualizar ${chosen.length} destaques`}
          </button>
        </>
      )}
    </Dialog>
  );
}
