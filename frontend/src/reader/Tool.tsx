import { DragEvent } from 'react';
import { Picture, PictureName, named } from '../icons';

/** A button of the bar over the page, larger than those of `icons.tsx`: it is what one uses while reading. */
export const Tool = ({ picture, name, main, pressed, disabled, onClick, onLift }: { picture: PictureName; name: string; main?: boolean; pressed?: boolean; disabled?: boolean; onClick: () => void; /** It may also be dragged. */ onLift?: (e: DragEvent) => void }) => (
  <button className={`w-9 h-8 grid place-items-center rounded disabled:opacity-50 ${main ? 'bg-[#1d5fb8] text-white hover:bg-[#2370cd]' : 'hover:bg-raised aria-pressed:bg-line'}`} {...named(name)} aria-pressed={pressed} disabled={disabled} onClick={onClick} draggable={!!onLift} onDragStart={onLift}>
    <Picture name={picture} className="w-5 h-5" full={picture === 'star' && pressed} />
  </button>
);
