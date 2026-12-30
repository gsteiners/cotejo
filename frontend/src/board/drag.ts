import type { DragEvent } from 'react';
import { dragLabel } from '../codes/drop';
import { tr } from '../lang';

/** What goes to the board, by the ids of now. */
export interface Picked { marks?: number[]; citations?: number[] }

/** What a drag to the board carries: the ids of the highlights, one in each line, and those of the citations with a `c` before. */
export const MARK_TYPE = 'application/x-cotejo-marks';

export function liftMarks(e: DragEvent, marks: { id: number; text: string; comment: string }[]) {
  e.dataTransfer.setData(MARK_TYPE, marks.map((h) => h.id).join('\n'));
  e.dataTransfer.effectAllowed = 'copy';
  dragLabel(e, marks.length > 1 ? tr`${marks.length} destaques` : marks[0].text || marks[0].comment || tr`Recorte da página`);
}
export function liftCitation(e: DragEvent, c: { id: number; cited_author_name: string; cited_title: string }) {
  e.dataTransfer.setData(MARK_TYPE, `c${c.id}`);
  e.dataTransfer.effectAllowed = 'copy';
  dragLabel(e, [c.cited_author_name, c.cited_title].filter(Boolean).join(', ') || tr`Autor não identificado`);
}
export function pickedIn(e: DragEvent): Picked {
  const said = e.dataTransfer.getData(MARK_TYPE).split('\n');
  return { marks: said.map(Number).filter(Boolean), citations: said.filter((x) => x.startsWith('c')).map((x) => Number(x.slice(1))).filter(Boolean) };
}
