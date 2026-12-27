import type { DragEvent } from 'react';
import { dragLabel } from '../codes/drop';
import { tr } from '../lang';

/** What a drag to the board carries: the ids of the highlights, one in each line. */
export const MARK_TYPE = 'application/x-cotejo-marks';

export function liftMarks(e: DragEvent, marks: { id: number; text: string; comment: string }[]) {
  e.dataTransfer.setData(MARK_TYPE, marks.map((h) => h.id).join('\n'));
  e.dataTransfer.effectAllowed = 'copy';
  dragLabel(e, marks.length > 1 ? tr`${marks.length} destaques` : marks[0].text || marks[0].comment || tr`Recorte da página`);
}
export const marksIn = (e: DragEvent) => e.dataTransfer.getData(MARK_TYPE).split('\n').map(Number).filter(Boolean);
