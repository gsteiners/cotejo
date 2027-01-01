import { ReactNode, useEffect, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { Box, TextCheck, TextWord } from '../types';

// The words of a page whose text was done again, and the form that corrects them: for the screen that checks the text and for the Reader.

export const around = (boxes: Box[]): Box => [Math.min(...boxes.map((b) => b[0])), Math.min(...boxes.map((b) => b[1])), Math.max(...boxes.map((b) => b[2])), Math.max(...boxes.map((b) => b[3]))];
export const over = (inside: Box, [x0, y0, x1, y1]: Box) => ({
  left: `${((inside[0] - x0) / (x1 - x0)) * 100}%`, top: `${((inside[1] - y0) / (y1 - y0)) * 100}%`,
  width: `${((inside[2] - inside[0]) / (x1 - x0)) * 100}%`, height: `${((inside[3] - inside[1]) / (y1 - y0)) * 100}%`,
});

/** A piece of a page as it is printed, with some words marked in it. */
export function Piece({ id, page, area, words = [], scale = 2 }: { id: number; page: number; area: Box; words?: Box[]; scale?: number }) {
  const wide = area[2] - area[0], high = area[3] - area[1];
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="text-xs text-muted">{tr`Não consegui desenhar este pedaço da página.`}</p>;
  return (
    <div className="relative max-w-full bg-white rounded-sm overflow-hidden" style={{ width: wide * scale, aspectRatio: `${wide} / ${high}` }}>
      <img className="block w-full h-full" loading="lazy" draggable={false} alt={tr`Pedaço da página como foi impressa`} src={api.pagePiece(id, page, area, Math.ceil(wide * scale * Math.min(2, devicePixelRatio)))} onError={() => setFailed(true)} />
      {words.map((b, n) => <span key={n} className="absolute rounded-[2px] outline-2 outline-offset-1 outline-[#e76624]" style={over(b, area)} />)}
    </div>
  );
}

/** The lines where some words are, with a little of what is around. */
export function near(boxes: Box[], [, , width, height]: TextCheck['pages'][number], [across, down] = [110, 14]): Box {
  const [x0, y0, x1, y1] = around(boxes);
  return [Math.max(0, x0 - across), Math.max(0, y0 - down), Math.min(width, x1 + across), Math.min(height, y1 + down)].map((v) => Math.round(v * 10) / 10) as Box;
}

/** What is written of some words, as the server joins them: one cut at the end of a line is whole. */
const textOf = (words: TextWord[]) => words.reduce((all, w, n) => (n && w.row !== words[n - 1].row && /[\p{L}\d_]-$/u.test(all) ? all.slice(0, -1) + w.text : `${all}${n ? ' ' : ''}${w.text}`), '');

export function WordForm({ words, busy, onSave, onBack, onTyped, children }: { words: TextWord[]; busy: boolean; /** Whether there is something written that would be lost. */ onTyped?: (typed: boolean) => void; onSave: (text: string, note: number) => void; onBack?: () => void; children: ReactNode }) {
  const was = textOf(words), called = words[words.length - 1].note;
  const [text, setText] = useState(was);
  const [note, setNote] = useState(called ? String(called) : '');
  const same = text.trim() === was && Number(note) === called;
  useEffect(() => onTyped?.(!same), [same]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSave(text, Number(note)); }}>
      {children}
      <label className="block"><span className="label">{words.length > 1 ? tr`Estas palavras` : tr`Esta palavra`}</span><input className="field" autoFocus value={text} onChange={(e) => setText(e.target.value)} onFocus={(e) => e.target.select()} /></label>
      <label className="block"><span className="label">{tr`Número da nota chamada depois dela, se houver`}</span><input className="field w-20" inputMode="numeric" pattern="\d{0,4}" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={busy}>{same ? tr`Está certo` : tr`Trocar`}</button>
        <button type="button" className="btn" disabled={busy} title={tr`Uma mancha, um risco ou parte de uma figura: sai do texto`} onClick={() => onSave('', 0)}>{tr`Não é texto`}</button>
        {onBack && <button type="button" className="btn" disabled={busy} onClick={onBack}>{tr`Desfazer`}</button>}
      </div>
    </form>
  );
}
