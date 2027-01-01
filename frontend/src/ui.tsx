import { DependencyList, ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { CloseButton, Picture, PictureName, named } from './icons';
import { tr } from './lang';
import { valueOf } from './theme';
import { STANCES } from './types';

/** Loads on mount and whenever `deps` change; answers that arrive out of order are ignored. */
export function useData<T>(load: () => Promise<T>, deps: DependencyList) {
  const [state, setState] = useState<{ data: T | null; error: string }>({ data: null, error: '' });
  const turn = useRef(0);
  const reload = useCallback(() => {
    const mine = ++turn.current;
    return load().then(
      (data) => { if (mine === turn.current) setState({ data, error: '' }); },
      (e) => { if (mine === turn.current) setState({ data: null, error: e.message }); },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    reload();
    return () => { turn.current++; };
  }, [reload]);
  /** An answer still on its way is older than this. */
  const set = useCallback((data: T) => { turn.current++; setState({ data, error: '' }); }, []);
  return { ...state, reload, set };
}

/** What is written, a moment after the last letter. */
export function useSettled<T>(value: T, wait: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => { const timer = setTimeout(() => setSettled(value), wait); return () => clearTimeout(timer); }, [value, wait]);
  return settled;
}

/** Runs a button's work, keeping it disabled meanwhile and holding on to the error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try {
      await work();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run, clear: () => setError('') };
}

export const ErrorNote = ({ children }: { children: ReactNode }) => (children ? <p role="alert" className="error">{children}</p> : null);

export function Loading({ error }: { error?: string }) {
  return error ? <ErrorNote>{error}</ErrorNote> : <p className="text-muted p-4">{tr`Carregando…`}</p>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card p-8 text-center max-w-xl mx-auto my-8">
      <h2 className="title">{title}</h2>
      <div className="text-muted mt-2">{children}</div>
    </div>
  );
}

export function Dialog({ title, onClose, children, wide, still, firm }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean; /** A click outside does not close it, as what was written would be lost. */ firm?: boolean; /** Its top stays where it is when what is inside grows, as with parts that open. */ still?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current!.showModal(); // it gives the focus to the first button, unless a field is marked to have it
    ref.current!.querySelector<HTMLElement>('[data-first]')?.focus();
    // The focus falls out when what had it goes, as a button that was clicked, and the screen behind would then answer to the keys: Esc would not close this.
    const keep = (e: KeyboardEvent) => {
      if (e.target instanceof Element && e.target.closest('dialog')) return;
      e.stopPropagation();
      ref.current!.focus();
    };
    addEventListener('keydown', keep, true);
    return () => removeEventListener('keydown', keep, true);
  }, []);
  return (
    <dialog ref={ref} tabIndex={-1} onClose={onClose} onMouseDown={(e) => !firm && e.target === ref.current && ref.current!.close()}
      className={`card m-auto p-0 text-inherit outline-none w-full ${wide ? 'max-w-3xl' : 'max-w-lg'} ${still ? 'mt-[5vh] max-h-[90vh]' : ''}`}>
      <div className="p-5">
        <div className="flex items-center mb-4">
          <h2 className="title flex-1">{title}</h2>
          <CloseButton onClick={() => ref.current!.close()} />
        </div>
        {children}
      </div>
    </dialog>
  );
}

const FOLDS = 'cotejo.secoes';
const keptFolds = (): Record<string, boolean> => { try { return JSON.parse(localStorage.getItem(FOLDS) ?? '{}') ?? {}; } catch { return {}; } };

/**
 * A part of a panel that opens and closes, by its title or by the bracket beside what it has. Closed, `says` tells in a few words what is in it,
 * so that nobody has to open it to know. Whether it is open is kept by `id`, in this browser: the panel of the next work comes the same way.
 * What is inside is there also when it is closed, as the fields of a form have to go with it: one that is wrong opens its part.
 */
export function Fold({ id, title, says, bad, usual = false, shown = false, children }: {
  id: string; title: string; says?: ReactNode; bad?: boolean; /** Open until the user says otherwise. */ usual?: boolean; /** Somebody asked for this very part. */ shown?: boolean; children: ReactNode;
}) {
  const [open, setOpen] = useState(() => shown || (keptFolds()[id] ?? usual));
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => { if (shown) ref.current!.scrollIntoView({ block: 'nearest' }); }, [shown]);
  const change = (on: boolean) => {
    if (on === open) return; // the browser also tells of those that come open
    setOpen(on);
    localStorage.setItem(FOLDS, JSON.stringify({ ...keptFolds(), [id]: on }));
  };
  /** At once, with no movement: the browser only says what is wrong in a field that it can already show. */
  const openNow = () => { ref.current!.dataset.now = ''; ref.current!.open = true; };
  return (
    <details ref={ref} className="fold" open={open} onToggle={(e) => { delete e.currentTarget.dataset.now; change(e.currentTarget.open); }} onInvalidCapture={openNow}>
      <summary>
        <span className="fold-arrow" aria-hidden>▸</span>
        <h3 className="font-semibold whitespace-nowrap">{title}</h3>
        {says && <span className={`ml-auto min-w-0 truncate text-xs ${bad ? 'text-bad' : 'text-muted'}`} title={typeof says === 'string' ? says : undefined}>{says}</span>}
      </summary>
      <div className="flex gap-1.5 pb-3">
        <button type="button" className="fold-side" tabIndex={-1} aria-label={tr`Recolher ${title}`} title={tr`Recolher`} onClick={() => { change(false); ref.current!.querySelector('summary')!.focus(); }} />
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </details>
  );
}

/** With `pictures`, where there is little room: only the tab that is open is written, and the others are a picture and how many there are. */
export function Tabs<T extends string>({ value, options, pictures, onChange }: { value: T; options: Record<T, string>; pictures?: Record<T, [PictureName, count?: number]>; onChange: (v: T) => void }) {
  if (pictures) return (
    <div role="tablist" className="flex gap-0.5">
      {(Object.keys(options) as T[]).map((k) => (
        <button key={k} role="tab" aria-selected={k === value} className={`tab flex items-center gap-1 px-1.5 text-xs tabular-nums ${k === value ? 'min-w-0' : 'shrink-0'}`} {...named(pictures[k][1] == null ? options[k] : `${options[k]} (${pictures[k][1]})`)} onClick={() => onChange(k)}>
          <Picture name={pictures[k][0]} />{k === value && <span className="truncate">{options[k]}</span>}{pictures[k][1]}
        </button>
      ))}
    </div>
  );
  return (
    <div role="tablist" className="flex flex-wrap gap-1">
      {(Object.keys(options) as T[]).map((k) => (
        <button key={k} role="tab" aria-selected={k === value} className="tab" onClick={() => onChange(k)}>{options[k]}</button>
      ))}
    </div>
  );
}

export function Stance({ value }: { value: string }) {
  const s = STANCES[value] ?? STANCES.cites;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted whitespace-nowrap">
      <span className="w-2 h-2 rounded-full" style={{ background: s.color }} />{s.label}
    </span>
  );
}

export const Markdown = ({ children }: { children: string }) => (
  <div className="prose"><ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown></div>
);

export const download = (name: string, content: string, type: string) => saveFile(name, new Blob([content], { type: `${type};charset=utf-8` }));

export function saveFile(name: string, content: Blob) {
  const url = URL.createObjectURL(content);
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

export const fileName = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/**
 * Outside the page the names of the colours and of the letters say nothing: what they are now goes in their place. The background, `data-back`,
 * does not go, so that the drawing takes that of the page it is put in. `none` is `transparent` for the programs that do not know this word, and paint it black.
 */
export function saveSvg(svg: SVGSVGElement, name: string) {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  for (const back of copy.querySelectorAll('[data-back]')) back.remove();
  const text = new XMLSerializer().serializeToString(copy).replaceAll('"transparent"', '"none"').replace(/var\((--[\w-]+)\)/g, (_, of) => valueOf(of).replaceAll('"', "'"));
  download(`${fileName(name)}.svg`, text, 'image/svg+xml');
}
