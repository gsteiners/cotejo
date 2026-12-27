import { IconButton } from '../icons';
import { tr } from '../lang';

/** Over what is open in the right panel: back to the list, and to the one before or after it. The names say the keys, `K` and `J`. */
export const PanelBar = ({ position, previous, next, onList, onStep }: { position: string; previous: string; next: string; onList: () => void; onStep: (by: number) => void }) => (
  <div className="flex items-center gap-2 px-3 py-2 border-b border-line">
    <IconButton picture="list" name={tr`Voltar à lista (Esc)`} onClick={onList} />
    <span className="text-xs text-muted flex-1 text-center tabular-nums">{position}</span>
    <IconButton picture="up" name={previous} onClick={() => onStep(-1)} />
    <IconButton picture="down" name={next} onClick={() => onStep(1)} />
  </div>
);
