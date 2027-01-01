import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { CloseButton, named } from '../icons';
import { tr } from '../lang';
import { href } from '../route';
import type { Note, PageContent } from '../types';
import { Loading, useData } from '../ui';
import type { Look } from './Appearance';
import { DocumentView, ViewProps } from './DocumentView';
import { PageBox } from './PageBox';
import type { Target } from './PdfPages';
import type { Direction } from './Splitter';
import { Point, calledAt, whatIsAt } from './text';
import { useZoom } from './zoom';

/** What the second view shows. A new object goes there again. */
export interface Opened {
  document: number;
  /** When it is another work. */
  work: { id: number; title: string } | null;
  target: Target | null;
  /** The note it was opened for, marked in the text. */
  note: Note | null;
  /** What to tell of the place it was opened at. */
  remarks?: string[];
}

/** What is selected in the Reader, for the second view of the same file: it shows it too, and a click there chooses as in the first. */
export interface Chosen extends Pick<ViewProps, 'citations' | 'isDoubtful' | 'selected' | 'note' | 'passage' | 'noteHeld' | 'marked' | 'pale' | 'crop' | 'onReshape' | 'onResize'> {
  /** False while something is being written about what is selected: then a click here is only to look. */
  free: () => boolean;
  /** `go` is called with where the click leads. */
  onClick: (content: PageContent, offset: number | null, point: Point | undefined, go: (to: Target) => void) => void;
  onTwice: (go: (to: Target) => void) => boolean;
  onAway: () => void;
}

const nothing = () => {};
const never = () => false;

/**
 * A second view of the document, or of a cited work. Where it is and its zoom are kept here: it has no shortcuts of its own, and going
 * somewhere in it does not move the first view nor change the address. Of the same file, it shares what is selected (`chosen`), and its ends
 * can be dragged here too. Of another one, which is only to look things up, it just marks the note that was clicked.
 */
export function Second({ opened, version, look, showHighlights, chosen, onClose }: { opened: Opened; version: number; look: Look; showHighlights: boolean; /** Null when it shows another file. */ chosen: Chosen | null; onClose: () => void }) {
  const { data, error } = useData(() => api.document(opened.document), [opened.document, version]);
  const doc = data?.id === opened.document ? data : null;
  const [target, setTarget] = useState(opened.target);
  /** A note only looked at here, over the one that is selected. */
  const [note, setNote] = useState(opened.note);
  const [page, setPage] = useState(1);
  const [told, setTold] = useState(false);
  useEffect(() => { setTarget(opened.target); setNote(opened.note); setTold(false); }, [opened]);
  useEffect(() => { if (chosen?.note) setNote(null); }, [chosen?.note]);
  const zoom = useZoom(doc?.format === 'pdf', '.divisao');

  /** The place where the note of the last click is called, for the second of a double click; null when the click was not on a note. */
  const back = useRef<Target | null>(null);
  const mine = useRef(false); // the last click was only to look
  const onClick = (content: PageContent, offset: number | null, point?: Point) => {
    back.current = null;
    mine.current = !chosen?.free();
    if (!mine.current) {
      setNote(null);
      return chosen!.onClick(content, offset, point, setTarget);
    }
    const at = offset == null ? null : whatIsAt(content, offset, []);
    if (!at?.note) return;
    setNote(at.note);
    // The number of a note goes to the note, and two clicks in the note go back to its number.
    if (calledAt(content, offset!)) setTarget({ place: at.to! });
    else back.current = at.to && { place: at.to };
  };
  const onTwice = () => {
    if (!mine.current) return !!chosen?.onTwice(setTarget);
    if (!back.current) return false;
    setTarget(back.current);
    back.current = null;
    return true;
  };
  const looked = note?.document_id === doc?.id ? note : null;
  const outline = doc?.outline.filter((o) => o.level <= 2) ?? [];
  return (
    <section aria-label={tr`Segunda vista`} className="flex flex-col min-h-0 min-w-0">
      <div className="flex flex-wrap items-center gap-1.5 px-2 py-1 border-b border-line text-xs">
        {opened.work && <a className="link truncate max-w-48" href={href('leitor', opened.work.id, { d: opened.document, p: page })} title={tr`Abrir no Leitor, nesta página: ${opened.work.title}`}>{opened.work.title}</a>}
        {outline.length > 0 && (
          <select className="input flex-1 min-w-24 w-0" aria-label={tr`Capítulo na segunda vista`} value={outline.findLastIndex((o) => o.page_num <= page)} onChange={(e) => { const o = outline[Number(e.target.value)]; if (o) setTarget({ place: [o.page_num, o.offset] }); }}>
            <option value={-1}>{tr`Início`}</option>
            {outline.map((o, i) => <option key={i} value={i}>{'\u2003'.repeat(o.level - 1)}{o.title}</option>)}
          </select>
        )}
        {doc?.format === 'pdf' && <PageBox pages={doc.pages} page={page} onGo={(p) => setTarget({ place: [p, null] })} />}
        <span className="inline-flex ml-auto">
          <button className="btn rounded-r-none" onClick={() => zoom.step(-1)} disabled={!zoom.canStep(-1)} {...named(tr`Diminuir a segunda vista`)}>−</button>
          <button className="btn rounded-l-none border-l-0" onClick={() => zoom.step(1)} disabled={!zoom.canStep(1)} {...named(tr`Aumentar a segunda vista`)}>+</button>
        </span>
        <CloseButton name={tr`Fechar a divisão`} onClick={onClose} />
      </div>
      {!told && !!opened.remarks?.length && (
        <div className="flex items-start gap-1.5 px-2 py-1 border-b border-line text-xs">
          <p role="status" className="flex-1">{opened.remarks.join(' ')}</p>
          <CloseButton name={tr`Fechar o aviso`} onClick={() => setTold(true)} />
        </div>
      )}
      {doc ? (
        <DocumentView key={doc.id} quiet={chosen ? 'choosing' : 'looking'} doc={doc} version={version} look={look} citations={chosen?.citations ?? []} isDoubtful={chosen?.isDoubtful ?? never} selected={chosen?.selected ?? null}
          note={looked ?? chosen?.note ?? null} passage={looked && chosen?.noteHeld ? null : chosen?.passage ?? null} noteHeld={!looked && chosen?.noteHeld} marked={chosen?.marked ?? null} pale={chosen?.pale} crop={chosen?.crop} onReshape={chosen?.onReshape}
          target={target} selection={null} found={null} showHighlights={showHighlights} zoom={zoom.zoom} fit={zoom.fit} onZoom={zoom.by} onFits={zoom.setFits} onPageChange={setPage}
          onSelection={nothing} onResize={chosen?.onResize ?? nothing} onClick={onClick} onTwice={onTwice} onAway={() => { if (chosen?.free()) chosen.onAway(); }} />
      ) : <Loading error={error} />}
    </section>
  );
}

const ICONS: Record<'none' | Direction, { label: string; line?: string }> = {
  none: { label: tr`Sem divisão` }, beside: { label: tr`Dividir lado a lado`, line: 'M8 2.5v11' }, below: { label: tr`Dividir em cima e embaixo`, line: 'M1.5 8h13' },
};

/** The three ways of dividing the document. */
export const DivisionButtons = ({ value, onChange }: { value: Direction | null; onChange: (to: Direction | null) => void }) => (
  <span className="inline-flex" role="group" aria-label={tr`Divisão do documento`}>
    {(Object.keys(ICONS) as (keyof typeof ICONS)[]).map((k, i) => (
      <button key={k} className={`btn px-1.5 ${i ? 'border-l-0' : 'rounded-r-none'} ${i === 2 ? 'rounded-l-none' : i ? 'rounded-none' : ''}`} aria-pressed={(value ?? 'none') === k} {...named(ICONS[k].label)} onClick={() => onChange(k === 'none' ? null : k)}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.2" aria-hidden><rect x="1.5" y="2.5" width="13" height="11" rx="1.5" /><path d={ICONS[k].line} /></svg>
      </button>
    ))}
  </span>
);
