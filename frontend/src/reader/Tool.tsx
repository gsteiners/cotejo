import { DragEvent, ReactNode } from 'react';

/** The pictures of the bar over the page. Those of citing, translating and closing are of the bar of the tablet (`Selection.tsx`), and the others were drawn like them. */
const PICTURES = {
  code: <><path d="M3 4v7l9.4 9.4a1.6 1.6 0 0 0 2.2 0l5.8-5.8a1.6 1.6 0 0 0 0-2.2L11 3H4a1 1 0 0 0-1 1z" /><path d="M7.5 7.5h.01" strokeWidth="3" /></>,
  comment: <path d="M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-8.5L7 20.5V16H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z" />,
  cite: <><path d="M9.5 5C6.5 6 4 8.5 4 12.5V17h5.5v-5.5H6.7M18.5 5c-3 1-5.5 3.5-5.5 7.5" /><path d="M18 12.5v8M14 16.5h8" /></>,
  note: <><path d="M5 3h14a1 1 0 0 1 1 1v10.5L13.5 21H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" /><path d="M20 14.5h-6.5V21M8 8h8M8 12h4" /></>,
  star: <path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z" />,
  keep: <path d="M4.5 12.5l5 5 10-11" />,
  translate: <><path d="M2.5 5.5h11M8 3v2.5M11 5.5c-.8 3.5-4 7-8 8.5M5 8.5c1.2 2.5 3.5 4.5 6 5.5" /><path d="M12 21l4.5-10L21 21M13.6 17.5h5.8" /></>,
  panel: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M14.5 4v16" /></>,
  card: <><rect x="8" y="8" width="13" height="13" rx="1.5" /><path d="M16 4.5V4a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h.5" /></>,
  board: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 8.5h5v3.5H7zM13 14h4v2.5h-4zM12 10h3v4" /></>,
  close: <path d="M6 6l12 12M18 6L6 18" />,
} satisfies Record<string, ReactNode>;

/** A button of that bar: a picture, with its name for who does not see it and for who rests the mouse over it. */
export const Tool = ({ picture, name, main, pressed, disabled, onClick, onLift }: { picture: keyof typeof PICTURES; name: string; main?: boolean; pressed?: boolean; disabled?: boolean; onClick: () => void; /** It may also be dragged. */ onLift?: (e: DragEvent) => void }) => (
  <button className={`w-9 h-8 grid place-items-center rounded disabled:opacity-50 ${main ? 'bg-[#1d5fb8] text-white hover:bg-[#2370cd]' : 'hover:bg-raised aria-pressed:bg-line'}`} aria-label={name} title={name} aria-pressed={pressed} disabled={disabled} onClick={onClick} draggable={!!onLift} onDragStart={onLift}>
    <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{PICTURES[picture]}</svg>
  </button>
);
